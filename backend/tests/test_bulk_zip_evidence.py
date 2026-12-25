from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path
from uuid import uuid4
import zipfile
import openpyxl
from PIL import Image
import pytest
from app.services.bulk_zip_package import get_preview_staging_root
from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def _make_img(fmt: str = "JPEG", color: tuple[int, int, int] = (200, 120, 90), size: tuple[int, int] = (180, 140)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format=fmt)
    return buf.getvalue()


def _make_xlsx(headers: list[str], rows: list[list[object]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Return_Claims_Import"
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_zip(xlsx_bytes: bytes | None, files: dict[str, bytes], *, xlsx_name: str = "return_claims.xlsx") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if xlsx_bytes is not None:
            zf.writestr(xlsx_name, xlsx_bytes)
        for path_in_zip, data in files.items():
            zf.writestr(path_in_zip, data)
    return buf.getvalue()


STD_HEADERS = [
    "customer_name*", "customer_email*", "shipping_city*", "shipping_pin*",
    "order_id", "product_sku*", "product_name*", "product_price_inr*",
    "order_date", "delivery_date", "return_request_date",
    "return_reason_category*", "return_reason_text*", "refund_amount_inr*", "payment_method",
    "evidence_image_filenames", "evidence_description",
]


def test_zip_security_validation_missing_corrupt_and_rbac(client, test_db):
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    dlv_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)

    # 1. RBAC: ONLY Analyst can download ZIP template
    assert client.get("/api/v1/claims/bulk-import/zip-template").status_code == 401
    for forbidden_hdr in (admin_hdr, sup_hdr, dlv_hdr):
        assert client.get("/api/v1/claims/bulk-import/zip-template", headers=forbidden_hdr).status_code == 403
    tpl_zip = client.get("/api/v1/claims/bulk-import/zip-template", headers=analyst_hdr)
    assert tpl_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(tpl_zip.content), "r") as zf:
        assert "return_claims.xlsx" in zf.namelist()
        assert "evidence/CLM-EVIDENCE-001.jpg" in zf.namelist()
        assert "evidence/CLM-EVIDENCE-002.jpg" in zf.namelist()
        assert "evidence/CLM-EVIDENCE-003.png" in zf.namelist()

    # 2. Path traversal, macro workbooks, and symlinks inside ZIP are rejected cleanly (400)
    xlsx_ok = _make_xlsx(STD_HEADERS, [[
        "Sec User", "sec.zip@example.in", "Pune", "411038", "ORD-8101", "WH-400BLK",
        "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05",
        "Damaged in Transit", "Damaged earcup strap.", 4999, "UPI", "a.jpg", "Photo",
    ]])
    traversal_zip = _make_zip(xlsx_ok, {"evidence/../../evil.jpg": _make_img("JPEG")})
    assert client.post(
        "/api/v1/claims/bulk-import/preview",
        headers=analyst_hdr,
        files={"file": ("evil.zip", traversal_zip, "application/zip")},
    ).status_code == 400

    macro_zip = _make_zip(None, {"macro.xlsm": b"PK\x03\x04fake", "evidence/a.jpg": _make_img("JPEG")})
    assert client.post(
        "/api/v1/claims/bulk-import/preview",
        headers=analyst_hdr,
        files={"file": ("macro.zip", macro_zip, "application/zip")},
    ).status_code == 400

    sym_buf = io.BytesIO()
    with zipfile.ZipFile(sym_buf, "w") as zf:
        zf.writestr("return_claims.xlsx", xlsx_ok)
        zi = zipfile.ZipInfo("evidence/sym.jpg")
        zi.external_attr = 0o120777 << 16
        zf.writestr(zi, b"/etc/passwd")
    assert client.post(
        "/api/v1/claims/bulk-import/preview",
        headers=analyst_hdr,
        files={"file": ("sym.zip", sym_buf.getvalue(), "application/zip")},
    ).status_code == 400

    # 3. Missing image, corrupted image, disguised non-image, duplicate in-row refs, and unreferenced files
    mixed_rows = [
        # Row 2: Valid JPEG + PNG multi-image claim
        ["Valid Multi", "zip.multi@example.in", "Pune", "411038", "ORD-8201", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05", "Damaged in Transit", "Valid multi-image ZIP claim.", 4999, "UPI", "ok1.jpg;ok2.png", "Two customer photos"],
        # Row 3: Missing image reference
        ["Missing Ref", "zip.miss@example.in", "Pune", "411038", "ORD-8202", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05", "Empty Box", "Missing ref check.", 4999, "UPI", "nonexistent.jpg", ""],
        # Row 4: Corrupted image bytes
        ["Corrupt Ref", "zip.corrupt@example.in", "Pune", "411038", "ORD-8203", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05", "Empty Box", "Corrupt bytes check.", 4999, "UPI", "corrupt.jpg", ""],
        # Row 5: Disguised plain text renamed to .jpg (unsupported real format)
        ["Fake Img Ref", "zip.fakeimg@example.in", "Pune", "411038", "ORD-8204", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05", "Empty Box", "Renamed text check.", 4999, "UPI", "fake.jpg", ""],
        # Row 6: Duplicate filename within same row
        ["Dup InRow", "zip.dupinrow@example.in", "Pune", "411038", "ORD-8205", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05", "Empty Box", "Repeated filename check.", 4999, "UPI", "ok1.jpg;ok1.jpg", ""],
        # Row 7: Incorrect path characters inside Excel column
        ["Path InCell", "zip.pathcell@example.in", "Pune", "411038", "ORD-8206", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05", "Empty Box", "Slash inside filename.", 4999, "UPI", "evidence/ok1.jpg", ""],
        # Row 8: > 5 images on single claim
        ["Too Many", "zip.many@example.in", "Pune", "411038", "ORD-8207", "WH-400BLK", "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05", "Empty Box", "Exceeds max 5 images.", 4999, "UPI", "ok1.jpg;ok2.png;ok3.webp;ok4.jpg;ok5.png;ok6.jpg", ""],
    ]
    mixed_zip = _make_zip(
        _make_xlsx(STD_HEADERS, mixed_rows),
        {
            "evidence/ok1.jpg": _make_img("JPEG", (210, 100, 90)),
            "evidence/ok2.png": _make_img("PNG", (90, 210, 100)),
            "evidence/ok3.webp": _make_img("WEBP", (90, 100, 210)),
            "evidence/ok4.jpg": _make_img("JPEG", (120, 120, 120)),
            "evidence/ok5.png": _make_img("PNG", (140, 140, 140)),
            "evidence/ok6.jpg": _make_img("JPEG", (160, 160, 160)),
            "evidence/corrupt.jpg": b"\xff\xd8\xffcorrupt_truncated_garbage",
            "evidence/fake.jpg": b"Actually just plain ASCII text masquerading as JPEG!",
            "evidence/orphan_unused.png": _make_img("PNG", (50, 50, 50)),
        },
    )
    prev_resp = client.post(
        "/api/v1/claims/bulk-import/preview",
        headers=analyst_hdr,
        files={"file": ("mixed_pkg.zip", mixed_zip, "application/zip")},
    )
    assert prev_resp.status_code == 200, prev_resp.text
    p = prev_resp.json()
    assert p["is_zip_package"] is True
    assert p["total_rows"] == 7
    assert p["valid_rows"] == 1
    assert p["invalid_rows"] == 6
    assert p["total_evidence_images"] == 9
    assert p["matched_evidence_images"] >= 2
    assert p["missing_image_references"] >= 1
    assert p["invalid_or_corrupted_images"] == 2
    assert "orphan_unused.png" in p["unreferenced_image_files"]

    # Non-Analyst RBAC on preview, preview image, confirm, and error report
    img_key = p["rows"][0]["evidence_items"][0]["image_key"]
    assert client.get(f"/api/v1/claims/bulk-import/preview/{p['preview_id']}/image/{img_key}", headers=analyst_hdr).status_code == 200
    assert client.get(f"/api/v1/claims/bulk-import/preview/{p['preview_id']}/image/{img_key}", headers=admin_hdr).status_code == 403
    assert client.get(f"/api/v1/claims/bulk-import/preview/{p['preview_id']}/image/{img_key}", headers=sup_hdr).status_code == 403
    assert client.get(f"/api/v1/claims/bulk-import/preview/{p['preview_id']}/image/{img_key}", headers=dlv_hdr).status_code == 403
    assert client.post("/api/v1/claims/bulk-import/confirm", headers=admin_hdr, json={"preview_id": p["preview_id"]}).status_code == 403

    # Verify error report contains Archive_Evidence_Issues sheet
    err_rep = client.get(f"/api/v1/claims/bulk-import/preview/{p['preview_id']}/error-report", headers=analyst_hdr)
    assert err_rep.status_code == 200
    err_wb = openpyxl.load_workbook(io.BytesIO(err_rep.content))
    assert "Archive_Evidence_Issues" in err_wb.sheetnames

    # Cleanup staged preview temp directory
    from app.services.bulk_zip_package import cleanup_preview_staging
    cleanup_preview_staging(p["preview_id"])


def test_zip_bomb_and_excel_image_ref_without_zip_rejected(client, test_db):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")

    # 1. Excel-only upload referencing evidence images is rejected row-by-row (never silently discards evidence)
    xlsx_with_imgs = _make_xlsx(STD_HEADERS, [[
        "Excel Only WithImg", "excel.only.ref@example.in", "Pune", "411038", "ORD-8290", "WH-400BLK",
        "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-05",
        "Empty Box", "Referenced image in plain xlsx.", 4999, "UPI", "missing_in_xlsx.jpg", "Should require zip",
    ]])
    p_xlsx = client.post(
        "/api/v1/claims/bulk-import/preview",
        headers=analyst_hdr,
        files={"file": ("only.xlsx", xlsx_with_imgs, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert p_xlsx.status_code == 200
    assert p_xlsx.json()["valid_rows"] == 0
    assert p_xlsx.json()["invalid_rows"] == 1
    assert p_xlsx.json()["can_confirm"] is False

    # 2. High-ratio highly compressible fake entry (ZIP bomb heuristic) rejected cleanly
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("return_claims.xlsx", _make_xlsx(STD_HEADERS, []))
        # 2.5 MB of zeros compresses to ~3 KB -> >800:1 compression ratio (>100 limit)
        zf.writestr("evidence/bomb.jpg", b"\x00" * (2500 * 1024))
    bomb_resp = client.post(
        "/api/v1/claims/bulk-import/preview",
        headers=analyst_hdr,
        files={"file": ("bomb.zip", bomb_buf.getvalue(), "application/zip")},
    )
    assert bomb_resp.status_code == 400
    assert "bomb" in bomb_resp.json()["detail"].lower() or "ratio" in bomb_resp.json()["detail"].lower()


def test_full_zip_e2e_multi_claim_evidence_workflow_concurrency_cleanup_and_rbacs(client, test_db, monkeypatch):
    from app.core.config import get_settings

    sent_emails: list[str] = []

    class MockSMTP:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self):
            return (250, b"ok")

        def starttls(self, **kw):
            return (220, b"ok")

        def login(self, u, p):
            return (235, b"ok")

        def send_message(self, msg):
            sent_emails.append(msg["To"])
            return {}

    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "sender@returnshield.in")
    monkeypatch.setenv("SMTP_PASSWORD", "abcdefghijklmnop")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "sender@returnshield.in")
    monkeypatch.setenv("SMTP_USE_TLS", "true")
    get_settings.cache_clear()
    monkeypatch.setattr("smtplib.SMTP", MockSMTP)

    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    dlv_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)

    rows = [
        ["E2E Cust 1", "zip.e2e.1@example.in", "Pune", "411038", "ORD-8401", "WH-400BLK", "Studio Headphones", 4999, "2026-12-01", "2026-12-04", "2026-12-06", "Damaged in Transit", "Damaged headband hinge.", 4999, "UPI", "c1_a.jpg", "Headband hinge photo"],
        ["E2E Cust 2", "zip.e2e.2@example.in", "Mumbai", "400001", "ORD-8402", "SM-WATCH9", "Smart Watch Pro", 12999, "2026-12-01", "2026-12-04", "2026-12-06", "Empty Box", "Sealed carton empty inside.", 12999, "Card (Tokenized)", "c2_a.jpg;c2_b.png", "Empty tray & seal photos"],
        ["E2E Cust 3", "zip.e2e.3@example.in", "Bengaluru", "560034", "ORD-8403", "KB-MECH01", "Mechanical Keyboard", 3499, "2026-12-01", "2026-12-04", "2026-12-07", "Wrong Item / Counterfeit", "Wrong keycap layout received.", 3499, "NetBanking", "c3_a.webp", "WebP keyboard layout photo"],
        ["E2E Cust 4", "zip.e2e.4@example.in", "Hyderabad", "500081", "ORD-8404", "EB-TWS22", "True Wireless Earbuds", 2999, "2026-12-01", "2026-12-04", "2026-12-07", "Defective / Not Working", "Left earbud fails to pair.", 2999, "COD", "", "No image submitted by customer"],
        ["E2E Cust 5", "zip.e2e.5@example.in", "Delhi", "110016", "ORD-8405", "DK-USB4PRO", "USB-C Dock Pro", 6499, "2026-12-01", "2026-12-04", "2026-12-08", "Missing Accessories", "Power adapter missing in box.", 6499, "UPI", "c5_a.png", "Box contents photo"],
    ]
    zip_bytes = _make_zip(
        _make_xlsx(STD_HEADERS, rows),
        {
            "evidence/c1_a.jpg": _make_img("JPEG", (220, 80, 80)),
            "evidence/c2_a.jpg": _make_img("JPEG", (80, 220, 80)),
            "evidence/c2_b.png": _make_img("PNG", (80, 80, 220)),
            "evidence/c3_a.webp": _make_img("WEBP", (220, 200, 70)),
            "evidence/c5_a.png": _make_img("PNG", (160, 90, 200)),
        },
    )

    imported_cids: list[str] = []
    imported_imp_ids: list[str] = []
    try:
        prev = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("e2e_bundle.zip", zip_bytes, "application/zip")},
        )
        assert prev.status_code == 200, prev.text
        pdata = prev.json()
        assert pdata["is_zip_package"] is True
        assert pdata["valid_rows"] == 5
        assert pdata["matched_evidence_images"] == 5
        assert pdata["can_confirm"] is True

        # Concurrent confirm requests share idempotency -> exactly 5 claims created once
        with ThreadPoolExecutor(max_workers=3) as pool:
            resps = list(
                pool.map(
                    lambda _: client.post(
                        "/api/v1/claims/bulk-import/confirm",
                        headers=analyst_hdr,
                        json={"preview_id": pdata["preview_id"], "idempotency_key": f"idem-{pdata['preview_id']}"},
                    ),
                    range(3),
                )
            )
        assert all(r.status_code in (200, 201) for r in resps), [(r.status_code, r.text) for r in resps]
        assert len({r.json()["import_id"] for r in resps}) == 1
        final_imp = resps[0].json()
        imported_imp_ids.append(final_imp["import_id"])
        imported_cids.extend(final_imp["imported_claim_ids"])
        assert len(final_imp["imported_claim_ids"]) == 5
        assert final_imp["images_imported_count"] == 5
        assert final_imp["assignments_completed"] == 5
        assert len(sent_emails) == 5

        # Preview temp directory cleaned up after confirmation
        assert not (get_preview_staging_root() / pdata["preview_id"]).exists()

        # Verify multi-image claim (ORD-8402) has 2 customer_submitted_evidence records + authenticated fetch
        c2_summary = next(s for s in final_imp["created_claim_summaries"] if s["order_id"] == "ORD-8402")
        c2_id = c2_summary["claim_id"]
        assert c2_summary["evidence_count"] == 2
        ev_list = client.get(f"/api/v1/evidence/{c2_id}", headers=analyst_hdr).json()["items"]
        assert len(ev_list) == 2
        assert all(e["evidence_category"] == "customer_submitted_evidence" for e in ev_list)
        assert all(e["evidence_source"] == "customer_submitted_bulk_import" for e in ev_list)
        assert {e["original_filename"] for e in ev_list} == {"c2_a.jpg", "c2_b.png"}

        # Authenticated evidence image retrieval succeeds for Analyst, fails 401 unauthenticated
        cust_ev_id = ev_list[0]["evidence_id"]
        assert client.get(f"/api/v1/evidence/file/{cust_ev_id}").status_code == 401
        assert client.get(f"/api/v1/evidence/file/{cust_ev_id}", headers=analyst_hdr).status_code == 200
        # Delivery Agent cannot list /api/v1/evidence/{cid} (403) & Delivery Portal keeps own_evidence independent
        assert client.get(f"/api/v1/evidence/{c2_id}", headers=dlv_hdr).status_code == 403
        dlv_detail = client.get(f"/api/v1/delivery/claims/{c2_id}", headers=dlv_hdr).json()
        assert dlv_detail["evidence"] == []  # Customer images never populate courier's inspection list

        # Mandatory rule: Delivery Agent CANNOT submit feedback using customer-submitted evidence_id!
        bypass_attempt = client.post(
            f"/api/v1/delivery/claims/{c2_id}/feedback",
            headers=dlv_hdr,
            json={
                "inspection_status": "Item Condition Verified",
                "product_condition": "Physically Damaged",
                "packaging_condition": "Torn / Crushed",
                "tampering_or_usage_flag": "None",
                "observations": "Attempting to reuse customer evidence.",
                "evidence_ids": [cust_ev_id],
            },
        )
        assert bypass_attempt.status_code == 400
        assert "customer-submitted" in bypass_attempt.json()["detail"].lower()

        # Analyst investigates & forwards c2_id; Delivery Agent submits real independent inspection photo
        assert client.post(f"/api/v1/investigations/run/{c2_id}", headers=analyst_hdr).status_code == 200
        assert client.post(f"/api/v1/claims/{c2_id}/forward-to-supervisor", headers=analyst_hdr, json={}).status_code == 200

        real_fb = client.post(
            f"/api/v1/delivery/claims/{c2_id}/feedback",
            headers=dlv_hdr,
            data={
                "inspection_status": "Mismatch / Missing Suspected",
                "product_condition": "Missing Parts / Empty",
                "packaging_condition": "Opened / Resealed",
                "tampering_or_usage_flag": "Missing Item",
                "observations": "Courier inspection confirms inner tray missing at doorstep.",
            },
            files={"files": ("courier_doorstep.png", _make_img("PNG", (25, 95, 175)), "image/png")},
        )
        assert real_fb.status_code == 201, real_fb.text

        # Supervisor sees BOTH 2 customer-submitted photos and 1 Delivery Agent inspection photo separately!
        sup_dossier = client.get(f"/api/v1/supervisor/claims/{c2_id}", headers=sup_hdr).json()
        sup_cust_ev = [e for e in sup_dossier["evidence"] if e.get("evidence_source") == "customer_submitted_bulk_import"]
        sup_dlv_ev = [e for e in sup_dossier["evidence"] if e.get("uploaded_by_role") == "Delivery Agent"]
        assert len(sup_cust_ev) == 2
        assert len(sup_dlv_ev) == 1

        # Repeated ZIP upload -> detected as duplicate in preview, can_confirm=False, zero new records
        rep_prev = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("e2e_bundle_repeat.zip", zip_bytes, "application/zip")},
        ).json()
        assert rep_prev["duplicate_rows"] == 5
        assert rep_prev["valid_rows"] == 0
        assert rep_prev["can_confirm"] is False
    finally:
        # Clean up disk files + DB docs created by test
        for ev in test_db["evidence"].find({"claim_id": {"$in": imported_cids}}):
            if ev.get("storage_path"):
                Path(ev["storage_path"]).unlink(missing_ok=True)
        test_db["evidence"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["investigations"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["agent_executions"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["risk_assessments"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["delivery_feedback"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["return_claims"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["assignment_history"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["email_deliveries"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["notifications"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["orders"].delete_many({"order_id": {"$in": [f"ORD-840{i}" for i in range(1, 6)]}})
        test_db["customers"].delete_many({"email": {"$regex": r"^zip\.e2e\."}})
        test_db["claim_imports"].delete_many({"import_id": {"$in": imported_imp_ids}})
        monkeypatch.delenv("SMTP_HOST", raising=False)


def test_six_claim_zip_dataset_schema_aliases_invalid_categories_and_wrapper(client, test_db):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    zip_path = Path(r"C:\RETURN-SHIELD-AI\test\return_claims_verified_6_claims.zip")
    assert zip_path.is_file(), f"Verified 6-claim ZIP dataset missing at {zip_path}"
    raw_zip = zip_path.read_bytes()

    # 1. Preview of official 6-claim ZIP matches all 6 rows and all 6 images with zero unreferenced files
    prev_resp = client.post(
        "/api/v1/claims/bulk-import/preview",
        headers=analyst_hdr,
        files={"file": (zip_path.name, raw_zip, "application/zip")},
    )
    assert prev_resp.status_code == 200, prev_resp.text
    pdata = prev_resp.json()
    assert pdata["is_zip_package"] is True
    assert pdata["total_rows"] == 6
    assert pdata["valid_rows"] == 6
    assert pdata["invalid_rows"] == 0
    assert pdata["duplicate_rows"] == 0
    assert pdata["total_evidence_images"] == 6
    assert pdata["matched_evidence_images"] == 6
    assert pdata["missing_image_references"] == 0
    assert pdata["unreferenced_image_files"] == []
    assert pdata["invalid_or_corrupted_images"] == 0
    assert pdata["can_confirm"] is True
    for idx, row in enumerate(pdata["rows"]):
        assert row["status"] == "valid"
        assert row["evidence_status"] == "matched"
        assert len(row["evidence_items"]) == 1
        assert row["evidence_items"][0]["valid"] is True

    imported_cids: list[str] = []
    imported_imp_ids: list[str] = []
    try:
        # 2. Confirm 6-claim ZIP in isolated test DB & verify Workstation + Supervisor Review image access
        conf = client.post(
            "/api/v1/claims/bulk-import/confirm",
            headers=analyst_hdr,
            json={"preview_id": pdata["preview_id"], "idempotency_key": f"idem-6c-{pdata['preview_id']}"},
        )
        assert conf.status_code == 201, conf.text
        cdata = conf.json()
        imported_imp_ids.append(cdata["import_id"])
        imported_cids.extend(cdata["imported_claim_ids"])
        assert cdata["successful_count"] == 6
        assert cdata["images_imported_count"] == 6

        first_cid = cdata["imported_claim_ids"][0]
        assert test_db["return_claims"].find_one({"claim_id": first_cid}) is not None
        assert test_db["evidence"].count_documents({"claim_id": first_cid, "evidence_category": "customer_submitted_evidence"}) == 1

        # Verify Workstation (Analyst evidence list + binary file fetch) and Supervisor dossier include the image
        ws_ev = client.get(f"/api/v1/evidence/{first_cid}", headers=analyst_hdr).json()["items"]
        assert len(ws_ev) == 1
        assert client.get(f"/api/v1/evidence/file/{ws_ev[0]['evidence_id']}", headers=analyst_hdr).status_code == 200
        assert client.post(f"/api/v1/investigations/run/{first_cid}", headers=analyst_hdr).status_code == 200
        assert client.post(f"/api/v1/claims/{first_cid}/forward-to-supervisor", headers=analyst_hdr, json={}).status_code == 200

        sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
        sup_claim = client.get(f"/api/v1/supervisor/claims/{first_cid}", headers=sup_hdr).json()
        assert any(e["evidence_id"] == ws_ev[0]["evidence_id"] for e in sup_claim["evidence"])
        assert client.get(f"/api/v1/evidence/file/{ws_ev[0]['evidence_id']}", headers=sup_hdr).status_code == 200

        # 3. Missing required columns inside ZIP rejected cleanly with HTTP 400 naming exact columns
        bad_cols_zip = _make_zip(
            _make_xlsx(["customer_name", "customer_email"], [["Bad Cols", "bad.cols@example.in"]]),
            {"evidence/x.jpg": _make_img("JPEG")},
        )
        miss_resp = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("missing_cols.zip", bad_cols_zip, "application/zip")},
        )
        assert miss_resp.status_code == 400
        detail_low = miss_resp.json()["detail"].lower()
        for req_col in ("product_sku", "return_reason_category", "return_reason_text", "refund_amount_inr"):
            assert req_col in detail_low

        # 4. Invalid return_reason_category rejected in preview without passing validation
        bad_cat_xlsx = _make_xlsx(
            STD_HEADERS,
            [[
                "Bad Cat", "bad.cat@example.in", "Pune", "411038", "ORD-9799", "WH-400BLK",
                "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-06",
                "Unrecognized Fake Category", "Valid description text here.", 4999, "UPI", "x.jpg", "Note",
            ]],
        )
        bad_cat_resp = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("bad_cat.zip", _make_zip(bad_cat_xlsx, {"evidence/x.jpg": _make_img("JPEG")}), "application/zip")},
        )
        assert bad_cat_resp.status_code == 200
        bcat = bad_cat_resp.json()
        assert bcat["valid_rows"] == 0
        assert bcat["invalid_rows"] == 1
        assert bcat["can_confirm"] is False
        assert any("unsupported return_reason_category" in err.lower() for err in bcat["rows"][0]["errors"])

        # 5. Singular header alias ("Evidence Image Filename") + single wrapper folder ZIP both resolve cleanly
        singular_headers = [
            h if h != "evidence_image_filenames" else "Evidence Image Filename"
            for h in STD_HEADERS
        ]
        wrapped_xlsx = _make_xlsx(
            singular_headers,
            [[
                "Wrapper User", "wrap.user@example.in", "Pune", "411038", "ORD-9798", "WH-400BLK",
                "Headphones", 4999, "2026-12-01", "2026-12-03", "2026-12-06",
                "Damaged in Transit", "Wrapper folder + singular column alias test.", 4999, "UPI", "wrap_1.jpg", "Photo note",
            ]],
        )
        wrapped_buf = io.BytesIO()
        with zipfile.ZipFile(wrapped_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("package_root/return_claims.xlsx", wrapped_xlsx)
            zf.writestr("package_root/evidence/wrap_1.jpg", _make_img("JPEG", (150, 170, 200)))
        wrap_resp = client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("wrapped.zip", wrapped_buf.getvalue(), "application/zip")},
        )
        assert wrap_resp.status_code == 200, wrap_resp.text
        wdata = wrap_resp.json()
        assert wdata["valid_rows"] == 1
        assert wdata["matched_evidence_images"] == 1
        assert wdata["unreferenced_image_files"] == []

        # 6. Nested subdirectory inside evidence/ rejected cleanly (HTTP 400 security rule preserved)
        nested_ev_zip = _make_zip(wrapped_xlsx, {"evidence/nested/evil.jpg": _make_img("JPEG")})
        assert client.post(
            "/api/v1/claims/bulk-import/preview",
            headers=analyst_hdr,
            files={"file": ("nested.zip", nested_ev_zip, "application/zip")},
        ).status_code == 400

        # Cleanup temporary previews created by validation sub-checks
        from app.services.bulk_zip_package import cleanup_preview_staging
        for pid in (bcat["preview_id"], wdata["preview_id"]):
            cleanup_preview_staging(pid)
    finally:
        for ev in test_db["evidence"].find({"claim_id": {"$in": imported_cids}}):
            if ev.get("storage_path"):
                Path(ev["storage_path"]).unlink(missing_ok=True)
        test_db["evidence"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["investigations"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["agent_executions"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["risk_assessments"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["return_claims"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["assignment_history"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["notifications"].delete_many({"claim_id": {"$in": imported_cids}})
        test_db["orders"].delete_many({"order_id": {"$in": [f"ORD-970{i}" for i in range(1, 7)]}})
        test_db["customers"].delete_many({"email": {"$in": [
            "nikhil.deshpande@example.in", "shreya.nair@example.in", "arjun.malhotra@example.in",
            "divya.menon@example.in", "rohan.kapoor@example.in", "pooja.kulkarni@example.in",
        ]}})
        test_db["claim_imports"].delete_many({"import_id": {"$in": imported_imp_ids}})
