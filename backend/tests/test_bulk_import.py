from concurrent.futures import ThreadPoolExecutor
import io
import smtplib
import zipfile
import openpyxl
from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def _build_xlsx(headers: list[str], rows: list[list[object]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Return_Claims_Import"
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_bulk_import_template_validation_and_error_report(client, test_db):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    dlv_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)

    # Unauthorized & Delivery Agent forbidden
    assert client.get("/api/v1/claims/bulk-import/template").status_code == 401
    assert client.get("/api/v1/claims/bulk-import/template", headers=dlv_hdr).status_code == 403
    assert client.post("/api/v1/claims/bulk-import/preview", headers=dlv_hdr, files={"file": ("a.xlsx", b"x", "application/octet-stream")}).status_code == 403

    # Template download works and produces valid multi-sheet xlsx
    tpl = client.get("/api/v1/claims/bulk-import/template", headers=analyst_hdr)
    assert tpl.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(tpl.content))
    assert "Return_Claims_Import" in wb.sheetnames and "Field_Reference" in wb.sheetnames

    # Rejects spoofed extension / bad bytes
    bad_ext = client.post(
        "/api/v1/claims/bulk-import/preview",
        headers=analyst_hdr,
        files={"file": ("claims.csv", b"a,b,c", "text/csv")},
    )
    assert bad_ext.status_code == 400
    bad_magic = client.post(
        "/api/v1/claims/bulk-import/preview",
        headers=analyst_hdr,
        files={"file": ("spoof.xlsx", b"not-a-zip-archive", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert bad_magic.status_code == 400

    # Rejects macro workbook containing xl/vbaProject.bin
    macro_buf = io.BytesIO()
    with zipfile.ZipFile(macro_buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/vbaProject.bin", b"macro")
    assert (
        client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("macro.xlsx", macro_buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        ).status_code
        == 400
    )

    # Rejects missing required column headers
    missing_hdr_bytes = _build_xlsx(["customer_name", "customer_email"], [["A", "a@example.in"]])
    assert (
        client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("missing.xlsx", missing_hdr_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        ).status_code
        == 400
    )

    # Comprehensive row validation: valid + missing field + bad email + bad date + negative refund + formula injection + intra-file duplicate
    headers = [
        "customer_name*", "customer_email*", "shipping_city*", "shipping_pin*",
        "order_id", "product_sku*", "product_name*", "product_price_inr*",
        "order_date", "delivery_date", "return_reason_category*", "return_reason_text*",
        "refund_amount_inr*", "payment_method", "return_status",
    ]
    rows = [
        ["Valid User", "valid.row1@example.in", "Pune", "411038", "ORD-8801", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-04", "Empty Box", "Carton empty upon opening.", 4999, "UPI", "NEW"],
        ["", "missing.name@example.in", "Pune", "411038", "ORD-8802", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-04", "Empty Box", "Missing customer name.", 4999, "UPI", ""],
        ["Bad Email", "not-an-email", "Pune", "411038", "ORD-8803", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-04", "Empty Box", "Bad email check.", 4999, "UPI", ""],
        ["Bad Date", "baddate@example.in", "Pune", "411038", "ORD-8804", "WH-400BLK", "Headphones", 4999, "2026-12-10", "2026-12-02", "Empty Box", "Delivery before order.", 4999, "UPI", ""],
        ["Neg Refund", "neg@example.in", "Pune", "411038", "ORD-8805", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-04", "Empty Box", "Negative refund attempt.", -500, "UPI", ""],
        ["=CMD|calc", "formula@example.in", "Pune", "411038", "ORD-8806", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-04", "Empty Box", "Formula injection test.", 4999, "UPI", "ACCEPTED"],
        ["Valid User", "valid.row1@example.in", "Pune", "411038", "ORD-8801", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-04", "Empty Box", "Carton empty upon opening.", 4999, "UPI", "NEW"],
    ]
    prev_bytes = _build_xlsx(headers, rows)
    prev = client.post(
        "/api/v1/claims/bulk-import/preview",
        headers=analyst_hdr,
        files={"file": ("mixed_validation.xlsx", prev_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert prev.status_code == 200, prev.text
    p = prev.json()
    assert p["total_rows"] == 7
    assert p["valid_rows"] == 1
    assert p["invalid_rows"] == 5
    assert p["duplicate_rows"] == 1
    assert p["error_report_available"] is True

    # Download error report .xlsx
    err_rep = client.get(f"/api/v1/claims/bulk-import/preview/{p['preview_id']}/error-report", headers=analyst_hdr)
    assert err_rep.status_code == 200
    err_wb = openpyxl.load_workbook(io.BytesIO(err_rep.content))
    err_ws = err_wb.active
    assert err_ws.max_row == 7  # header + 6 failed/duplicate rows


def test_bulk_import_execution_assignment_emails_rbac_concurrency_and_no_agent(client, test_db, monkeypatch):
    from app.core.config import get_settings
    from app.services.bulk_import_service import dispatch_bulk_assignment_notifications_bg

    sent_mail_log: list[str] = []
    mail_cfg = {"fail": False}

    class MockSMTP:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self):
            pass

        def starttls(self, **kw):
            pass

        def login(self, u, p):
            pass

        def send_message(self, msg):
            if mail_cfg["fail"]:
                raise smtplib.SMTPException("Simulated transient SMTP outage")
            sent_mail_log.append(str(msg["To"]) + " | " + str(msg["Subject"]))

    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "ops@returnshield.in")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "ops@returnshield.in")
    get_settings.cache_clear()
    monkeypatch.setattr(smtplib, "SMTP", MockSMTP)

    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    dlv1_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)

    # Create a second eligible verified Delivery Agent so automatic assignment distributes across >1 eligible agent
    dlv2_resp = client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "full_name": "Bulk Test Courier Two",
            "email": "bulk.courier2@returnshield.in",
            "password": TEST_DELIVERY_PASSWORD,
            "role": "Delivery Agent",
            "is_active": True,
            "email_verified": True,
        },
    )
    assert dlv2_resp.status_code == 201
    dlv2_code = dlv2_resp.json()["user_code"]
    dlv2_hdr = auth_headers(client, "bulk.courier2@returnshield.in", TEST_DELIVERY_PASSWORD)

    headers = [
        "customer_name*", "customer_email*", "shipping_city*", "shipping_pin*",
        "order_id", "product_sku*", "product_name*", "product_price_inr*",
        "return_reason_category*", "return_reason_text*", "refund_amount_inr*", "payment_method",
    ]
    batch_rows = [
        [
            f"Bulk Cust {i}",
            f"bulk.cust.{i}@example.in",
            "Pune",
            "411038",
            f"ORD-770{i}",
            "WH-400BLK",
            "Wireless Headphones",
            4999,
            "Empty Box",
            f"Bulk imported claim item number {i} testing full integration.",
            4999,
            "UPI",
        ]
        for i in range(1, 7)
    ]

    imported_claim_ids: list[str] = []
    created_imp_ids: list[str] = []
    no_agent_import_id: str | None = None
    try:
        prev = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("batch6.xlsx", _build_xlsx(headers, batch_rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert prev.status_code == 200
        preview_id = prev.json()["preview_id"]

        # Concurrent double confirmation must insert claims ONLY ONCE via idempotency_key
        def _confirm():
            return client.post(
                "/api/v1/claims/bulk-import/confirm",
                headers=analyst_hdr,
                json={"preview_id": preview_id, "idempotency_key": preview_id},
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            r_a, r_b = [f.result() for f in (pool.submit(_confirm), pool.submit(_confirm))]
        assert r_a.status_code == 201 and r_b.status_code == 201
        res = r_a.json()
        assert res["import_id"] == r_b.json()["import_id"]
        assert res["successful_count"] == 6
        assert res["assignments_completed"] == 6
        assert res["assignments_pending"] == 0
        imported_claim_ids.extend(res["imported_claim_ids"])
        created_imp_ids.append(res["import_id"])
        assert len(set(imported_claim_ids)) == 6

        # Verify MongoDB schema, status, assignment history, audit logs, and role visibility
        assigned_agents_set = set()
        for cid in imported_claim_ids:
            clm = test_db["return_claims"].find_one({"claim_id": cid})
            assert clm["status"] == "DELIVERY_AGENT_ASSIGNED"
            assert clm["assignment_status"] == "assigned"
            assert clm["assigned_delivery_agent_id"] in ("USR-DLV-01", dlv2_code)
            assigned_agents_set.add(clm["assigned_delivery_agent_id"])
            assert test_db["assignment_history"].find_one({"claim_id": cid, "status": "assigned"}) is not None
            assert test_db["audit_logs"].find_one({"record_ref": cid, "event_type": "CLAIM_CREATED"}) is not None
            assert test_db["audit_logs"].find_one({"record_ref": cid, "event_type": "DELIVERY_AGENT_AUTO_ASSIGNED"}) is not None

        # Analyst and Supervisor see imported claims; Delivery Agents see ONLY their own assigned subset
        an_items = client.get("/api/v1/claims?page_size=100", headers=analyst_hdr).json()["items"]
        an_claims = {c["claim_id"] for c in an_items}
        for c in an_items:
            if c["claim_id"] in imported_claim_ids:
                assert c["delivery_agent_eligible"] is True
        sup_claims = {c["claim_id"] for c in client.get("/api/v1/supervisor/reviews", headers=sup_hdr).json()["all_claims"]}
        dlv1_claims = {c["claim_id"] for c in client.get("/api/v1/delivery/claims", headers=dlv1_hdr).json()["items"]}
        dlv2_claims = {c["claim_id"] for c in client.get("/api/v1/delivery/claims", headers=dlv2_hdr).json()["items"]}
        assert set(imported_claim_ids).issubset(an_claims)
        assert set(imported_claim_ids).issubset(sup_claims)
        assert dlv1_claims.isdisjoint(dlv2_claims)
        for cid in imported_claim_ids:
            clm_dlv = test_db["return_claims"].find_one({"claim_id": cid})["assigned_delivery_agent_id"]
            if clm_dlv == "USR-DLV-01":
                assert cid in dlv1_claims and cid not in dlv2_claims
            else:
                assert cid in dlv2_claims and cid not in dlv1_claims

        # Re-uploading the SAME Excel file detects ALL 6 rows as duplicates
        dup_prev = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("batch6_again.xlsx", _build_xlsx(headers, batch_rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert dup_prev.status_code == 200
        assert dup_prev.json()["duplicate_rows"] == 6
        assert dup_prev.json()["valid_rows"] == 0
        assert dup_prev.json()["can_confirm"] is False

        # Confirm automatic assignment notification emails fired via BackgroundTasks & idempotency holds
        assert len(sent_mail_log) == 6
        dispatch_bulk_assignment_notifications_bg(res["import_id"], imported_claim_ids[:2], {"user_code": "USR-ANANYA-04", "email": "ananya.sharma@returnshield.in"})
        assert len(sent_mail_log) == 6  # duplicate prevention verified

        # Test SMTP failure + Admin retry recovery on a separate mini-import
        mail_cfg["fail"] = True
        fail_rows = [["Fail Mail Cust", "fail.mail@example.in", "Pune", "411038", "ORD-7788", "WH-400BLK", "Headphones", 4999, "Empty Box", "Transient SMTP outage recovery test.", 4999, "UPI"]]
        p_fail = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("smtp_fail.xlsx", _build_xlsx(headers, fail_rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        ).json()
        c_fail = client.post(
            "/api/v1/claims/bulk-import/confirm",
            headers=analyst_hdr,
            json={"preview_id": p_fail["preview_id"]},
        ).json()
        created_imp_ids.append(c_fail["import_id"])
        fail_cid = c_fail["imported_claim_ids"][0]
        imported_claim_ids.append(fail_cid)
        assert test_db["return_claims"].find_one({"claim_id": fail_cid})["assignment_email_status"] == "failed"

        mail_cfg["fail"] = False
        retry_resp = client.post(f"/api/v1/claims/bulk-import/{c_fail['import_id']}/retry-emails", headers=admin_hdr)
        assert retry_resp.status_code == 200
        assert retry_resp.json()["queued"] == 1
        assert test_db["return_claims"].find_one({"claim_id": fail_cid})["assignment_email_status"] == "sent"

        # Import history endpoint visible to Admin
        hist = client.get("/api/v1/claims/bulk-import/history", headers=admin_hdr)
        assert hist.status_code == 200
        assert any(i["import_id"] == res["import_id"] for i in hist.json()["items"])

        # No eligible Delivery Agent available -> imported claim preserved as delivery_assignment_pending
        previously_active_dlvs = [
            u["user_code"]
            for u in test_db["users"].find({"role": "Delivery Agent", "is_active": True}, {"user_code": 1})
        ]
        test_db["users"].update_many({"role": "Delivery Agent"}, {"$set": {"is_active": False}})
        try:
            no_dlv_rows = [["No Agent Cust", "no.agent@example.in", "Mumbai", "400001", "ORD-7799", "WH-400BLK", "Headphones", 4999, "Empty Box", "Imported while all couriers inactive.", 4999, "UPI"]]
            p_none = client.post(
                "/api/v1/claims/bulk-import/preview",
                headers=analyst_hdr,
                files={"file": ("no_agent.xlsx", _build_xlsx(headers, no_dlv_rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            ).json()
            c_none = client.post(
                "/api/v1/claims/bulk-import/confirm",
                headers=analyst_hdr,
                json={"preview_id": p_none["preview_id"]},
            )
            assert c_none.status_code == 201
            none_data = c_none.json()
            no_agent_import_id = none_data["import_id"]
            created_imp_ids.append(no_agent_import_id)
            imported_claim_ids.extend(none_data["imported_claim_ids"])
            assert none_data["assignments_completed"] == 0
            assert none_data["assignments_pending"] == 1
            pending_cid = none_data["imported_claim_ids"][0]
            pending_doc = test_db["return_claims"].find_one({"claim_id": pending_cid})
            assert pending_doc["status"] == "NEW"
            assert pending_doc["assignment_status"] == "delivery_assignment_pending"
        finally:
            if previously_active_dlvs:
                test_db["users"].update_many(
                    {"user_code": {"$in": previously_active_dlvs}},
                    {"$set": {"is_active": True}},
                )
    finally:
        test_db["return_claims"].delete_many({"claim_id": {"$in": imported_claim_ids}})
        test_db["assignment_history"].delete_many({"claim_id": {"$in": imported_claim_ids}})
        test_db["email_deliveries"].delete_many({"claim_id": {"$in": imported_claim_ids}})
        test_db["notifications"].delete_many({"claim_id": {"$in": imported_claim_ids}})
        test_db["orders"].delete_many({"order_id": {"$in": [f"ORD-770{i}" for i in range(1, 7)] + ["ORD-7788", "ORD-7799"]}})
        test_db["customers"].delete_many({"email": {"$regex": r"^(bulk\.cust\.|no\.agent|fail\.mail)"}})
        test_db["claim_imports"].delete_many({"import_id": {"$in": created_imp_ids}})
        test_db["users"].delete_one({"user_code": dlv2_code})
        monkeypatch.delenv("SMTP_HOST", raising=False)
        monkeypatch.delenv("SMTP_PORT", raising=False)
        monkeypatch.delenv("SMTP_USERNAME", raising=False)
        monkeypatch.delenv("SMTP_PASSWORD", raising=False)
        monkeypatch.delenv("SMTP_FROM_EMAIL", raising=False)
        get_settings.cache_clear()
