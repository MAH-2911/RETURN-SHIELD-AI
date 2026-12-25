from concurrent.futures import ThreadPoolExecutor
import io
from uuid import uuid4
import openpyxl
from pymongo.errors import DuplicateKeyError
from app.core.claim_identity import migrate_canonical_claim_fingerprints
from app.database.mongodb import ensure_indexes
from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def _build_xlsx(headers: list[str], rows: list[list[object]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_analyst_only_claim_creation_rbac_matrix(client, test_db):
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    dlv_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)

    # Seed temporary customer + order for RBAC matrix
    cust = client.post(
        "/api/v1/customers",
        headers=analyst_hdr,
        json={
            "full_name": "RBAC Matrix Customer",
            "email": "rbac.matrix.cust@example.in",
            "city": "Pune",
            "pin_code": "411038",
            "address_line": "Flat 101, Kothrud Main Road",
            "is_synthetic": True,
        },
    ).json()
    ord_doc = client.post(
        "/api/v1/orders",
        headers=analyst_hdr,
        json={
            "customer_id": cust["customer_id"],
            "sku": "WH-400BLK",
            "order_value_inr": 4999.0,
            "outbound_weight_grams": 520.0,
            "payment_method": "UPI",
            "is_synthetic": True,
        },
    ).json()

    created_claim_ids: list[str] = []
    try:
        claim_payload = {
            "customer_id": cust["customer_id"],
            "order_id": ord_doc["order_id"],
            "return_reason_category": "Damaged in Transit",
            "return_reason_text": "Hinge broken during return transit.",
            "refund_amount_inr": 4999.0,
            "courier_inbound_weight_grams": 490.0,
            "is_synthetic": True,
        }

        # Non-Analysts are strictly forbidden (403) from manual claim creation
        for forbidden_hdr in (admin_hdr, sup_hdr, dlv_hdr):
            assert client.post("/api/v1/claims", headers=forbidden_hdr, json=claim_payload).status_code == 403

        # Analyst creates manual claim successfully
        an_resp = client.post("/api/v1/claims", headers=analyst_hdr, json=claim_payload)
        assert an_resp.status_code == 201, an_resp.text
        created_claim_ids.append(an_resp.json()["claim_id"])

        # Bulk import endpoints strictly restricted to Analysts (403 for Admin/Supervisor/Delivery)
        headers = [
            "customer_name*", "customer_email*", "shipping_city*", "shipping_pin*",
            "order_id", "product_sku*", "product_name*", "product_price_inr*",
            "return_reason_category*", "return_reason_text*", "refund_amount_inr*", "payment_method",
        ]
        rows = [[
            "Analyst Bulk User", "rbac.bulk.cust@example.in", "Pune", "411038",
            "ORD-9951", "WH-400BLK", "Headphones", 4999,
            "Empty Box", "Carton empty in transit.", 4999, "UPI",
        ]]
        xlsx_bytes = _build_xlsx(headers, rows)

        an_preview = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("rbac.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert an_preview.status_code == 200
        preview_id = an_preview.json()["preview_id"]

        for forbidden_hdr in (admin_hdr, sup_hdr, dlv_hdr):
            assert client.get("/api/v1/claims/bulk-import/template", headers=forbidden_hdr).status_code == 403
            assert (
                client.post(
                    "/api/v1/claims/bulk-import/preview",
                    headers=forbidden_hdr,
                    files={"file": ("rbac.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                ).status_code
                == 403
            )
            assert client.post("/api/v1/claims/bulk-import/confirm", headers=forbidden_hdr, json={"preview_id": preview_id}).status_code == 403
            assert client.get(f"/api/v1/claims/bulk-import/preview/{preview_id}/error-report", headers=forbidden_hdr).status_code == 403

        # Simulation Lab: persist_claim=True blocked for Admin/Supervisor/Delivery, allowed for Analyst;
        # Admin/Supervisor still allowed when persist_claim=False
        for forbidden_hdr in (admin_hdr, sup_hdr, dlv_hdr):
            assert (
                client.post(
                    "/api/v1/simulation/run",
                    headers=forbidden_hdr,
                    json={"scenario_type": "product_swapping_indicators", "persist_claim": True},
                ).status_code
                == 403
            )
        assert (
            client.post(
                "/api/v1/simulation/run",
                headers=admin_hdr,
                json={"scenario_type": "product_swapping_indicators", "persist_claim": False},
            ).status_code
            == 200
        )

        # Admin retains read-only monitoring of claims & bulk-import history
        assert client.get("/api/v1/claims", headers=admin_hdr).status_code == 200
        assert client.get("/api/v1/claims/bulk-import/history", headers=admin_hdr).status_code == 200
    finally:
        test_db["return_claims"].delete_many({"claim_id": {"$in": created_claim_ids}})
        test_db["assignment_history"].delete_many({"claim_id": {"$in": created_claim_ids}})
        test_db["email_deliveries"].delete_many({"claim_id": {"$in": created_claim_ids}})
        test_db["orders"].delete_many({"order_id": ord_doc["order_id"]})
        test_db["customers"].delete_many({"customer_id": cust["customer_id"]})


def test_canonical_duplicate_prevention_manual_bulk_concurrency_and_variants(client, test_db):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")

    cust = client.post(
        "/api/v1/customers",
        headers=analyst_hdr,
        json={
            "full_name": "Canonical Dup Customer",
            "email": "canonical.dup.cust@example.in",
            "city": "Bengaluru",
            "pin_code": "560034",
            "address_line": "Block 4, Koramangala Street",
            "is_synthetic": True,
        },
    ).json()
    ord1 = client.post(
        "/api/v1/orders",
        headers=analyst_hdr,
        json={
            "customer_id": cust["customer_id"],
            "sku": "WH-400BLK",
            "order_value_inr": 4999.0,
            "outbound_weight_grams": 520.0,
            "payment_method": "UPI",
            "is_synthetic": True,
        },
    ).json()
    ord_conc = client.post(
        "/api/v1/orders",
        headers=analyst_hdr,
        json={
            "customer_id": cust["customer_id"],
            "sku": "WH-400BLK",
            "order_value_inr": 4999.0,
            "outbound_weight_grams": 520.0,
            "payment_method": "UPI",
            "is_synthetic": True,
        },
    ).json()

    created_claim_ids: list[str] = []
    created_imp_ids: list[str] = []
    try:
        # 1. Exact manual duplicate rejected with 409 + existing claim_id (no duplicate assignment/email)
        manual_payload = {
            "customer_id": cust["customer_id"],
            "order_id": ord1["order_id"],
            "return_reason_category": "Damaged in Transit",
            "return_reason_text": "Crushed corner packaging with broken earcup.",
            "refund_amount_inr": 4999.0,
            "courier_inbound_weight_grams": 510.0,
            "is_synthetic": True,
        }
        r1 = client.post("/api/v1/claims", headers=analyst_hdr, json=manual_payload)
        assert r1.status_code == 201, r1.text
        first_cid = r1.json()["claim_id"]
        created_claim_ids.append(first_cid)

        r2 = client.post("/api/v1/claims", headers=analyst_hdr, json=manual_payload)
        assert r2.status_code == 409
        assert first_cid in r2.json()["detail"]

        # Minor whitespace/casing normalization on manual API also blocked (409)
        variant_payload = {
            **manual_payload,
            "return_reason_category": "  damaged  in   transit ",
            "return_reason_text": "Crushed corner   packaging WITH broken earcup.",
        }
        r3 = client.post("/api/v1/claims", headers=analyst_hdr, json=variant_payload)
        assert r3.status_code == 409
        assert test_db["assignment_history"].count_documents({"claim_id": first_cid}) == 1

        # 2. Separate genuine return request on same order+SKU using external_request_id succeeds; repeating it fails 409
        r_ext = client.post(
            "/api/v1/claims",
            headers=analyst_hdr,
            json={**manual_payload, "external_request_id": "RMA-PARTIAL-02"},
        )
        assert r_ext.status_code == 201, r_ext.text
        created_claim_ids.append(r_ext.json()["claim_id"])
        r_ext_dup = client.post(
            "/api/v1/claims",
            headers=analyst_hdr,
            json={**manual_payload, "external_request_id": "rma-partial-02"},
        )
        assert r_ext_dup.status_code == 409

        # 3. Concurrent manual submissions on same payload -> exactly 1 succeeds (201), others rejected (409)
        conc_payload = {
            "customer_id": cust["customer_id"],
            "order_id": ord_conc["order_id"],
            "return_reason_category": "Missing Accessories",
            "return_reason_text": "USB cable missing from inner retail tray.",
            "refund_amount_inr": 4999.0,
            "is_synthetic": True,
        }
        with ThreadPoolExecutor(max_workers=4) as pool:
            conc_res = list(
                pool.map(
                    lambda _: client.post("/api/v1/claims", headers=analyst_hdr, json=conc_payload),
                    range(4),
                )
            )
        codes = sorted(r.status_code for r in conc_res)
        assert codes == [201, 409, 409, 409], codes
        conc_cid = next(r.json()["claim_id"] for r in conc_res if r.status_code == 201)
        created_claim_ids.append(conc_cid)

        # 4. Bulk Excel: multi-SKU same order_id (ORD-9910 + WH-400BLK & SM-WATCH9),
        # separate return_request_date, re-upload duplicate check, & case/space variants
        headers = [
            "customer_name*", "customer_email*", "shipping_city*", "shipping_pin*",
            "order_id", "product_sku*", "product_name*", "product_price_inr*",
            "order_date", "delivery_date", "return_request_date",
            "return_reason_category*", "return_reason_text*", "refund_amount_inr*", "payment_method",
        ]
        batch_rows = [
            ["Bulk Dup Cust", "bulk.dup.check@example.in", "Mumbai", "400001", "ORD-9910", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05", "Defective / Not Working", "Left speaker dead on arrival.", 4999, "UPI"],
            # Multi-SKU on same ORD-9910 -> MUST BE ALLOWED
            ["Bulk Dup Cust", "bulk.dup.check@example.in", "Mumbai", "400001", "ORD-9910", "SM-WATCH9", "Smart Watch", 12999, "2026-12-01", "2026-12-03", "2026-12-05", "Wrong Item / Counterfeit", "Different strap variant received.", 12999, "UPI"],
            # Distinct return_request_date on same ORD-9910 + WH-400BLK -> MUST BE ALLOWED
            ["Bulk Dup Cust", "bulk.dup.check@example.in", "Mumbai", "400001", "ORD-9910", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-10", "Defective / Not Working", "Left speaker dead on arrival.", 4999, "UPI"],
        ]
        p1 = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("multi.xlsx", _build_xlsx(headers, batch_rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert p1.status_code == 200, p1.text
        assert p1.json()["valid_rows"] == 3
        c1 = client.post("/api/v1/claims/bulk-import/confirm", headers=analyst_hdr, json={"preview_id": p1.json()["preview_id"]})
        assert c1.status_code == 201, c1.text
        created_imp_ids.append(c1.json()["import_id"])
        created_claim_ids.extend(c1.json()["imported_claim_ids"])
        assert c1.json()["successful_count"] == 3

        # Re-upload exact same file AND formatted/whitespace variant -> ALL marked duplicate, can_confirm=False
        variant_rows = [
            ["Bulk Dup Cust", "BULK.DUP.CHECK@example.in", "Mumbai", "400001", " ord-9910 ", "wh-400blk", "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05", " defective / not  working ", "Left speaker   dead on arrival.", "4999.00", "UPI"],
            batch_rows[1],
            batch_rows[2],
        ]
        p2 = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("reupload.xlsx", _build_xlsx(headers, variant_rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert p2.status_code == 200
        p2_data = p2.json()
        assert p2_data["valid_rows"] == 0
        assert p2_data["duplicate_rows"] == 3
        assert p2_data["can_confirm"] is False
        assert all(r["existing_claim_id"] for r in p2_data["rows"])

        # 5. Direct DB unique index enforcement check on fingerprint_enforced=True
        sample_doc = dict(test_db["return_claims"].find_one({"claim_id": first_cid}))
        sample_doc.pop("_id", None)
        sample_doc["claim_id"] = f"CLM-{uuid4().hex[:5].upper()}"
        try:
            test_db["return_claims"].insert_one(sample_doc)
            assert False, "Expected MongoDB unique_canonical_claim_fingerprint DuplicateKeyError"
        except DuplicateKeyError:
            pass
    finally:
        test_db["return_claims"].delete_many({"claim_id": {"$in": created_claim_ids}})
        test_db["assignment_history"].delete_many({"claim_id": {"$in": created_claim_ids}})
        test_db["email_deliveries"].delete_many({"claim_id": {"$in": created_claim_ids}})
        test_db["orders"].delete_many({"order_id": {"$in": [ord1["order_id"], ord_conc["order_id"], "ORD-9910"]}})
        test_db["customers"].delete_many({"$or": [{"customer_id": cust["customer_id"]}, {"email": "bulk.dup.check@example.in"}]})
        test_db["claim_imports"].delete_many({"import_id": {"$in": created_imp_ids}})


def test_historical_duplicate_migration_and_fraud_network_clusters(client, test_db):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")

    # 1. Non-destructive historical duplicate migration test
    # Temporarily drop unique index & insert two pre-existing legacy duplicates lacking fingerprints
    try:
        test_db["return_claims"].drop_index("unique_canonical_claim_fingerprint")
    except Exception:
        pass
    legacy_ids = ["CLM-99911", "CLM-99912"]
    try:
        for cid_idx, legacy_cid in enumerate(legacy_ids):
            test_db["return_claims"].insert_one({
                "claim_id": legacy_cid,
                "customer_id": "CUST-LEGACY-DUP",
                "order_id": "ORD-LEGACY-DUP",
                "product_sku": "WH-400BLK",
                "return_reason_category": "Damaged in Transit",
                "return_reason_text": "Pre-existing legacy record before canonical index.",
                "refund_amount_inr": 4999.0,
                "status": "NEW",
                "created_at": f"2026-10-0{cid_idx + 1}T10:00:00Z",
            })
        mig = migrate_canonical_claim_fingerprints(test_db)
        assert mig["historical_conflicts"] >= 1
        ensure_indexes(test_db)

        first_leg = test_db["return_claims"].find_one({"claim_id": "CLM-99911"})
        second_leg = test_db["return_claims"].find_one({"claim_id": "CLM-99912"})
        assert first_leg is not None and second_leg is not None  # BOTH preserved without deletion!
        assert {first_leg["fingerprint_enforced"], second_leg["fingerprint_enforced"]} == {True, False}
        assert test_db["claim_duplicate_reports"].count_documents({}) >= 1
    finally:
        test_db["return_claims"].delete_many({"claim_id": {"$in": legacy_ids}})
        test_db["claim_duplicate_reports"].delete_many({"conflicts.duplicate_claim_id": {"$in": legacy_ids}})

    # 2. Fraud Network Graph dynamic discovery (no PIN snowballing & no 3-customer truncation)
    test_cust_ids = ["CUST-8901", "CUST-8902", "CUST-8903"]
    try:
        test_db["customers"].insert_many([
            {
                "customer_id": "CUST-8901",
                "full_name": "Graph Cluster Alpha",
                "email": "graph.alpha@example.in",
                "city": "Pune",
                "pin_code": "411038",
                "address_line": "Unique Street 101",
                "device_ids": ["DEV-NET-TEST-89"],
                "ip_addresses": [],
                "is_synthetic": True,
            },
            {
                "customer_id": "CUST-8902",
                "full_name": "Graph Cluster Beta",
                "email": "graph.beta@example.in",
                "city": "Pune",
                "pin_code": "411038",
                "address_line": "Unique Street 202",
                "device_ids": ["DEV-NET-TEST-89"],
                "ip_addresses": [],
                "is_synthetic": True,
            },
            {
                # Same PIN 411038 but DIFFERENT address and NO shared device/IP -> MUST NOT merge!
                "customer_id": "CUST-8903",
                "full_name": "Isolated SamePIN Resident",
                "email": "graph.iso@example.in",
                "city": "Pune",
                "pin_code": "411038",
                "address_line": "Completely Separate Avenue 999",
                "device_ids": ["DEV-UNIQUE-8903"],
                "ip_addresses": ["192.0.2.99"],
                "is_synthetic": True,
            },
        ])
        graph_resp = client.get("/api/v1/graph", headers=analyst_hdr)
        assert graph_resp.status_code == 200
        gdata = graph_resp.json()
        assert gdata["total_clusters"] == len(gdata["suspicious_clusters"])
        discovered_cluster = next(
            (cl for cl in gdata["suspicious_clusters"] if "CUST-8901" in cl["customer_ids"]),
            None,
        )
        assert discovered_cluster is not None
        assert "CUST-8902" in discovered_cluster["customer_ids"]
        assert "CUST-8903" not in discovered_cluster["customer_ids"]
        assert discovered_cluster["customer_count"] >= 2
        assert discovered_cluster["entity_count"] >= 1
    finally:
        test_db["customers"].delete_many({"customer_id": {"$in": test_cust_ids}})
