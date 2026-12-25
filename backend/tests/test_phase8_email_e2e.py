from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy
import io
import smtplib
from PIL import Image, ImageDraw
from tests.conftest import (
    TEST_DELIVERY_EMAIL,
    TEST_DELIVERY_PASSWORD,
    TEST_DELIVERY_UNVERIFIED_EMAIL,
    auth_headers,
)

from app.audit.logger import verify_audit_chain
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.services import email_service
from app.services.report_service import build_investigation_report


def _img(color: tuple[int, int, int], text: str) -> bytes:
    im = Image.new("RGB", (320, 200), color=color)
    d = ImageDraw.Draw(im)
    d.rectangle([8, 8, 312, 192], outline=(20, 20, 20), width=3)
    d.text((20, 24), text, fill=(10, 10, 10))
    b = io.BytesIO()
    im.save(b, format="PNG")
    return b.getvalue()


def test_phase8_eight_claims_canonical_reassignment_email_change_and_observability(client, test_db, monkeypatch):
    """
    Phase 3, 4, 5, 7 & 8 end-to-end verification in isolated `return_shield_ai_test`:
      1. Normal return (CLM-8001)
      2. Repeated historical returns (CLM-8002)
      3. Mismatched visual evidence (CLM-8003)
      4. Missing evidence (CLM-8004)
      5. Unusual refund behavior (CLM-8005)
      6. Multiple risk indicators (CLM-8006)
      7. Reassignment USR-DLV-01 -> USR-DLV-02 -> USR-DLV-01 (CLM-8007)
      8. Email address changed & verified AFTER claim creation (CLM-8008)
      Plus DEFERRED (451) classification, stale-JWT user_code identity lookup, and audit chain integrity.
    """
    sent_log: list[dict] = []

    class TelemetryMockSMTP:
        def __init__(self, host, port, timeout=15):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self):
            return (250, b"OK")

        def starttls(self, context=None):
            return (220, b"Ready")

        def login(self, user, pwd):
            return (235, b"2.7.0 Accepted")

        def send_message(self, msg):
            sent_log.append({"to": str(msg["To"]), "subject": str(msg["Subject"]), "raw": msg.as_bytes()})
            return {}

    monkeypatch.setenv("SMTP_HOST", "smtp.mock.local")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "sender@returnshield.in")
    monkeypatch.setenv("SMTP_PASSWORD", "MockPass16Chars!")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "sender@returnshield.in")
    monkeypatch.setenv("SMTP_FROM_NAME", "RETURN SHIELD AI")
    monkeypatch.setenv("SMTP_USE_TLS", "true")
    monkeypatch.setattr(smtplib, "SMTP", TelemetryMockSMTP)
    get_settings.cache_clear()

    from app.services.seed_service import ensure_initial_admin
    monkeypatch.setenv("ADMIN_NAME", "Phase8 Strict Admin")
    monkeypatch.setenv("ADMIN_EMAIL", "phase8.admin@returnshield.in")
    monkeypatch.setenv("ADMIN_PASSWORD", "Phase8#Admin2026!")
    get_settings.cache_clear()
    test_db["users"].delete_many({"role": "admin"})
    ensure_initial_admin(test_db)

    # Restore clean USR-DLV-01 verified & USR-DLV-02 unverified initially
    test_db["users"].update_one(
        {"user_code": "USR-DLV-01"},
        {
            "$set": {
                "full_name": "Vikramjeet Verma",
                "email": TEST_DELIVERY_EMAIL,
                "password_hash": hash_password(TEST_DELIVERY_PASSWORD),
                "role": "Delivery Agent",
                "is_active": True,
                "email_verified": True,
                "access_status": "allowed",
            }
        },
        upsert=True,
    )
    test_db["users"].update_one(
        {"user_code": "USR-DLV-02"},
        {
            "$set": {
                "full_name": "Karan Deshmukh",
                "email": TEST_DELIVERY_UNVERIFIED_EMAIL,
                "password_hash": hash_password(TEST_DELIVERY_PASSWORD),
                "role": "Delivery Agent",
                "is_active": True,
                "email_verified": False,
                "access_status": "allowed",
            }
        },
        upsert=True,
    )

    admin_hdr = auth_headers(client, "phase8.admin@returnshield.in", "Phase8#Admin2026!")
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    dlv1_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)

    now = datetime.now(timezone.utc)
    cust_ids: list[str] = []
    ord_ids: list[str] = []
    claim_ids: list[str] = []

    try:
        # Phase 2 canonical identity check: token with stale email claim STILL resolves authoritative DB email via user_code
        dlv1_user = test_db["users"].find_one({"user_code": "USR-DLV-01"})
        assert dlv1_user is not None
        stale_email_tok = create_access_token({
            "sub": str(dlv1_user["_id"]),
            "user_code": "USR-DLV-01",
            "email": "stale.old.jwt@example.com",
            "role": "Delivery Agent",
            "token_version": int(dlv1_user.get("token_version", 0)),
        })
        me_from_stale = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {stale_email_tok}"})
        assert me_from_stale.status_code == 200
        assert me_from_stale.json()["email"] == TEST_DELIVERY_EMAIL

        scenarios = [
            ("CLM-8001", "CUST-8001", "ORD-8001", "WH-400BLK", 4999.0, 380.0, 376.0, "Defective / Not Working", "Normal return valid details", True, None),
            ("CLM-8002", "CUST-8002", "ORD-8002", "SW-AMOLED", 14990.0, 240.0, 235.0, "Does Not Match Description", "Repeated historical returns", True, None),
            ("CLM-8003", "CUST-8003", "ORD-8003", "KB-MECH01", 8299.0, 980.0, 190.0, "Wrong Item / Counterfeit", "Mismatched visual evidence", True, None),
            ("CLM-8004", "CUST-8004", "ORD-8004", "CAM-4K88", 64500.0, 1180.0, 1170.0, "Defective / Not Working", "Missing customer evidence", False, None),
            ("CLM-8005", "CUST-8005", "ORD-8005", "DOCK-USBC", 6750.0, 340.0, 335.0, "Damaged in Transit", "Unusual refund amount requested", True, 18500.0),
            ("CLM-8006", "CUST-8006", "ORD-8006", "CAM-4K88", 64500.0, 1180.0, 180.0, "Empty Box Received", "Multiple risk indicators present", True, None),
            ("CLM-8007", "CUST-8007", "ORD-8007", "WH-400BLK", 4999.0, 380.0, 375.0, "Defective / Not Working", "Reassignment A to B scenario", True, None),
            ("CLM-8008", "CUST-8008", "ORD-8008", "WH-400BLK", 4999.0, 380.0, 375.0, "Defective / Not Working", "Post-claim email change scenario", True, None),
        ]

        for idx, (cid, cuid, oid, sku, val, out_w, in_w, rcat, rtxt, up_ev, refund_ov) in enumerate(scenarios, start=1):
            assert client.post(
                "/api/v1/customers",
                headers=analyst_hdr,
                json={
                    "customer_id": cuid,
                    "full_name": f"Phase8 Synthetic Subject {idx}",
                    "email": f"phase8.subj{idx}@example.in",
                    "city": "Pune",
                    "pin_code": "411038",
                    "address_line": f"{idx} Phase8 Test Street",
                    "device_ids": ["DEV-PH8-SHARED"] if idx in (2, 6) else [f"DEV-PH8-{idx}"],
                    "ip_addresses": ["198.51.100.88"] if idx in (2, 6) else [f"198.51.100.{20 + idx}"],
                    "is_synthetic": True,
                },
            ).status_code == 201
            cust_ids.append(cuid)
            if idx in (2, 6):
                test_db["customers"].update_one({"customer_id": cuid}, {"$set": {"total_orders": 5, "total_returns": 4, "claims_90d": 4}})

            assert client.post(
                "/api/v1/orders",
                headers=analyst_hdr,
                json={
                    "order_id": oid,
                    "customer_id": cuid,
                    "sku": sku,
                    "order_value_inr": val,
                    "outbound_weight_grams": out_w,
                    "delivered_at": (now - timedelta(days=2)).isoformat(),
                    "payment_method": "UPI",
                    "shipping_city": "Pune",
                    "shipping_pin": "411038",
                    "is_synthetic": True,
                },
            ).status_code == 201
            ord_ids.append(oid)

            before = len(sent_log)
            assert client.post(
                "/api/v1/claims",
                headers=analyst_hdr,
                json={
                    "claim_id": cid,
                    "customer_id": cuid,
                    "order_id": oid,
                    "product_sku": sku,
                    "return_reason_category": rcat,
                    "return_reason_text": rtxt,
                    "refund_amount_inr": refund_ov or val,
                    "courier_inbound_weight_grams": in_w,
                    "return_request_date": now.date().isoformat(),
                    "external_request_id": f"PH8-E2E-{idx:02d}",
                    "is_synthetic": True,
                },
            ).status_code == 201
            claim_ids.append(cid)

            assert len(sent_log) == before + 1
            assert TEST_DELIVERY_EMAIL in sent_log[-1]["to"]

            if up_ev:
                assert client.post(
                    "/api/v1/evidence/upload",
                    headers=analyst_hdr,
                    data={"claim_id": cid, "analyst_note": "Customer photo", "evidence_category": "product_evidence"},
                    files={"file": (f"{cid}_cust.png", _img((230, 220, 210), f"{cid} CUST"), "image/png")},
                ).status_code == 201

            # For claims 1..6 execute full standard report PDF dispatch immediately to USR-DLV-01
            if idx <= 6:
                assert client.post(f"/api/v1/investigations/run/{cid}", headers=analyst_hdr).status_code == 200
                before_rpt = len(sent_log)
                assert client.post(f"/api/v1/claims/{cid}/forward-to-supervisor", headers=analyst_hdr, json={}).status_code == 200
                assert len(sent_log) == before_rpt + 1
                assert TEST_DELIVERY_EMAIL in sent_log[-1]["to"]
                msg_obj = message_from_bytes(sent_log[-1]["raw"], policy=policy.default)
                pdfs = [p.get_payload(decode=True) for p in msg_obj.walk() if p.get_content_type() == "application/pdf"]
                assert len(pdfs) == 1 and pdfs[0].startswith(b"%PDF")

                # Check Phase 7 observability fields
                rpt_sum = client.get(f"/api/v1/reports/{cid}", headers=sup_hdr).json()["email_delivery"]
                assert rpt_sum["email_type"] == "investigation_report"
                assert rpt_sum["assigned_delivery_agent_id"] == "USR-DLV-01"
                assert rpt_sum["delivery_state"] == "SMTP_ACCEPTED"
                assert rpt_sum["inbox_delivery_verified"] is False
                assert rpt_sum["masked_recipient_email"] is not None
                assert rpt_sum["assignment_notification"]["delivery_state"] == "SMTP_ACCEPTED"

        # Scenario 7 (CLM-8007): Reassignment A (USR-DLV-01) -> B (USR-DLV-02) -> A (USR-DLV-01)
        dlv2_email = "agent.b.verified@example.com"
        test_db["users"].update_one(
            {"user_code": "USR-DLV-02"},
            {"$set": {"email": dlv2_email, "email_verified": True, "is_active": True, "access_status": "allowed"}},
        )
        assert client.post("/api/v1/investigations/run/CLM-8007", headers=analyst_hdr).status_code == 200
        before_re = len(sent_log)
        re_ab = client.post(
            "/api/v1/claims/CLM-8007/assign-delivery-agent",
            headers=admin_hdr,
            json={"delivery_agent_id": "USR-DLV-02", "force_reassign": True, "reason": "Phase 8 manual A to B reassignment"},
        )
        assert re_ab.status_code == 200, re_ab.text
        assert re_ab.json()["assigned_delivery_agent_id"] == "USR-DLV-02"
        assert len(sent_log) == before_re + 1
        assert dlv2_email in sent_log[-1]["to"] and TEST_DELIVERY_EMAIL not in sent_log[-1]["to"]

        # Forward to Supervisor -> report goes ONLY to Agent B
        before_fwd7 = len(sent_log)
        assert client.post("/api/v1/claims/CLM-8007/forward-to-supervisor", headers=analyst_hdr, json={}).status_code == 200
        assert len(sent_log) == before_fwd7 + 1
        assert dlv2_email in sent_log[-1]["to"] and TEST_DELIVERY_EMAIL not in sent_log[-1]["to"]

        # Reassign B -> A back cleanly; epoch guarantees A receives BOTH new assignment AND report without old lock blocking!
        before_re_ba = len(sent_log)
        re_ba = client.post(
            "/api/v1/claims/CLM-8007/assign-delivery-agent",
            headers=admin_hdr,
            json={"delivery_agent_id": "USR-DLV-01", "force_reassign": True, "reason": "Phase 8 round-trip B to A check"},
        )
        assert re_ba.status_code == 200, re_ba.text
        assert len(sent_log) == before_re_ba + 2
        assert TEST_DELIVERY_EMAIL in sent_log[-2]["to"] and TEST_DELIVERY_EMAIL in sent_log[-1]["to"]

        # Scenario 8 (CLM-8008) & Phase 3 complete account lifecycle:
        # 1. Authenticate as USR-DLV-01 -> record user_code
        assert client.get("/api/v1/auth/me", headers=dlv1_hdr).json()["user_code"] == "USR-DLV-01"
        new_dlv1_email = "vikramjeet.phase8.new@example.com"
        before_upd = len(sent_log)
        upd_e = client.patch("/api/v1/users/USR-DLV-01/email", headers=admin_hdr, json={"email": new_dlv1_email})
        assert upd_e.status_code == 200, upd_e.text
        assert len(sent_log) == before_upd + 1
        ver_parsed = message_from_bytes(sent_log[-1]["raw"], policy=policy.default)
        ver_part = ver_parsed.get_body(preferencelist=("plain", "html")) if ver_parsed.is_multipart() else ver_parsed
        ver_raw = str(ver_part.get_content() if ver_part is not None else ver_parsed.as_string())
        tok_line = [ln for ln in ver_raw.splitlines() if "token=" in ln][0]
        raw_ver_tok = tok_line.split("token=")[-1].strip()
        assert client.post("/api/v1/auth/verify-email", json={"token": raw_ver_tok}).status_code == 200

        # Old JWT rejected (token_version incremented), old email rejected (401), new email logs in (200)
        assert client.get("/api/v1/auth/me", headers=dlv1_hdr).status_code == 401
        assert client.post("/api/v1/auth/login", json={"email": TEST_DELIVERY_EMAIL, "password": TEST_DELIVERY_PASSWORD}).status_code == 401
        new_dlv1_hdr = auth_headers(client, new_dlv1_email, TEST_DELIVERY_PASSWORD)
        assert client.get("/api/v1/delivery/claims/CLM-8008", headers=new_dlv1_hdr).status_code == 200

        # Existing CLM-8008 assignment retry + investigation report PDF dispatch BOTH go to new verified email
        before_retry8 = len(sent_log)
        retry8 = client.post("/api/v1/claims/CLM-8008/retry-assignment-notification", headers=sup_hdr)
        assert retry8.status_code == 200
        assert retry8.json()["delivery"]["recipient_email"] == new_dlv1_email
        assert retry8.json()["delivery"]["last_retry_at"] is not None
        assert len(sent_log) == before_retry8 + 1
        assert new_dlv1_email in sent_log[-1]["to"] and TEST_DELIVERY_EMAIL not in sent_log[-1]["to"]

        assert client.post("/api/v1/investigations/run/CLM-8008", headers=analyst_hdr).status_code == 200
        before_fwd8 = len(sent_log)
        assert client.post("/api/v1/claims/CLM-8008/forward-to-supervisor", headers=analyst_hdr, json={}).status_code == 200
        assert len(sent_log) == before_fwd8 + 1
        assert new_dlv1_email in sent_log[-1]["to"] and TEST_DELIVERY_EMAIL not in sent_log[-1]["to"]

        # Verify DEFERRED classification on SMTP 451
        assert email_service._classify_smtp_error_state(451, "4.3.0 Please try again later") == "DEFERRED"
        assert email_service._classify_smtp_error_state(550, "5.1.1 User unknown") == "BOUNCED"
        assert email_service._classify_smtp_error_state(554, "5.7.1 Message rejected") == "REJECTED"

        assert verify_audit_chain(test_db)["verified"] is True
    finally:
        # Restore baseline seeded users and clean synthetic Phase 8 artifacts
        test_db["users"].update_one(
            {"user_code": "USR-DLV-01"},
            {"$set": {"email": TEST_DELIVERY_EMAIL, "email_verified": True, "is_active": True, "access_status": "allowed"}},
        )
        test_db["users"].update_one(
            {"user_code": "USR-DLV-02"},
            {"$set": {"email": TEST_DELIVERY_UNVERIFIED_EMAIL, "email_verified": False, "is_active": True, "access_status": "allowed"}},
        )
        test_db["users"].delete_many({"role": "admin", "email": "phase8.admin@returnshield.in"})
        ensure_initial_admin(test_db)
        if claim_ids:
            for col in (
                "return_claims",
                "investigations",
                "risk_assessments",
                "evidence",
                "delivery_feedback",
                "supervisor_decisions",
                "analyst_decisions",
                "assignment_history",
                "email_deliveries",
                "notifications",
                "reports",
            ):
                test_db[col].delete_many({"claim_id": {"$in": claim_ids}})
        if ord_ids:
            test_db["orders"].delete_many({"order_id": {"$in": ord_ids}})
        if cust_ids:
            test_db["customers"].delete_many({"customer_id": {"$in": cust_ids}})
        get_settings.cache_clear()
