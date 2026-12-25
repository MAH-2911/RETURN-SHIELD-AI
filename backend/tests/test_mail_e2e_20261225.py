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
from app.core.security import hash_password


def _png_bytes(color: tuple[int, int, int], label: str) -> bytes:
    img = Image.new("RGB", (320, 200), color=color)
    draw = ImageDraw.Draw(img)
    draw.rectangle([8, 8, 312, 192], outline=(20, 20, 20), width=3)
    draw.text((20, 24), label, fill=(10, 10, 10))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_mail_e2e_20261225_six_claims_full_workflow_and_delivery_telemetry(client, test_db, monkeypatch):
    """
    Phase 5 & 6 E2E Dataset (prefix MAIL-E2E-20261225) in isolated return_shield_ai_test:
      Creates 6 distinct synthetic customers, orders, and claims covering:
        1. Normal return with valid customer & order information
        2. Return with repeated historical returns
        3. Return with mismatched visual evidence
        4. Return with missing evidence
        5. Return with unusual refund behavior
        6. Return with multiple risk indicators
      Executes full 15-step workflow per claim targeting USR-DLV-01 only,
      capturing RFC 5322 headers, SMTP_ACCEPTED telemetry, PDF report dispatch,
      cross-agent RBAC isolation, Supervisor adjudication, and SHA-256 audit chain.
    """
    dispatched_raw: list[bytes] = []

    class CapturingSMTP:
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
            dispatched_raw.append(msg.as_bytes())
            return {}

    monkeypatch.setenv("SMTP_HOST", "smtp.mock.local")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "sender@returnshield.in")
    monkeypatch.setenv("SMTP_PASSWORD", "MockPass16Chars!")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "sender@returnshield.in")
    monkeypatch.setenv("SMTP_FROM_NAME", "RETURN SHIELD AI")
    monkeypatch.setenv("SMTP_USE_TLS", "true")
    monkeypatch.setattr(smtplib, "SMTP", CapturingSMTP)
    get_settings.cache_clear()

    # Ensure USR-DLV-01 & USR-DLV-02 exist cleanly (previous session tests may reset/modify users)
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
            },
            "$setOnInsert": {"token_version": 0, "last_login": None, "created_at": datetime.now(timezone.utc) - timedelta(days=90)},
        },
        upsert=True,
    )

    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    dlv1_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)
    dlv2_hdr = auth_headers(client, TEST_DELIVERY_UNVERIFIED_EMAIL, TEST_DELIVERY_PASSWORD)

    now = datetime.now(timezone.utc)
    cust_ids: list[str] = []
    ord_ids: list[str] = []
    claim_ids: list[str] = []

    try:
        scenarios = [
            {
                "cust_id": "CUST-251201",
                "ord_id": "ORD-251201",
                "clm_id": "CLM-251201",
                "ext": "MAIL-E2E-20261225-01",
                "name": "MAIL-E2E-20261225 Normal Buyer",
                "email": "mail.e2e.01@example.in",
                "sku": "WH-400BLK",
                "val": 4999.0,
                "out_wt": 380.0,
                "in_wt": 376.0,
                "reason_cat": "Defective / Not Working",
                "reason_txt": "Normal return: left audio channel intermittent.",
                "upload_cust_ev": True,
                "sup_decision": "ACCEPTED",
            },
            {
                "cust_id": "CUST-251202",
                "ord_id": "ORD-251202",
                "clm_id": "CLM-251202",
                "ext": "MAIL-E2E-20261225-02",
                "name": "MAIL-E2E-20261225 Repeat Returner",
                "email": "mail.e2e.02@example.in",
                "sku": "KB-MECH01",
                "val": 8299.0,
                "out_wt": 980.0,
                "in_wt": 960.0,
                "reason_cat": "Missing Parts",
                "reason_txt": "Repeated historical returns profile: keycap accessory missing.",
                "upload_cust_ev": True,
                "sup_decision": "REJECTED",
            },
            {
                "cust_id": "CUST-251203",
                "ord_id": "ORD-251203",
                "clm_id": "CLM-251203",
                "ext": "MAIL-E2E-20261225-03",
                "name": "MAIL-E2E-20261225 Mismatched Visual",
                "email": "mail.e2e.03@example.in",
                "sku": "SW-AMOLED",
                "val": 14990.0,
                "out_wt": 240.0,
                "in_wt": 190.0,
                "reason_cat": "Wrong Item / Counterfeit",
                "reason_txt": "Mismatched visual evidence compared to catalog reference.",
                "upload_cust_ev": True,
                "sup_decision": "REJECTED",
            },
            {
                "cust_id": "CUST-251204",
                "ord_id": "ORD-251204",
                "clm_id": "CLM-251204",
                "ext": "MAIL-E2E-20261225-04",
                "name": "MAIL-E2E-20261225 Missing Evidence",
                "email": "mail.e2e.04@example.in",
                "sku": "CAM-4K88",
                "val": 64500.0,
                "out_wt": 1180.0,
                "in_wt": 1170.0,
                "reason_cat": "Defective / Not Working",
                "reason_txt": "Missing evidence submission on high-value body.",
                "upload_cust_ev": False,
                "sup_decision": "ACCEPTED",
            },
            {
                "cust_id": "CUST-251205",
                "ord_id": "ORD-251205",
                "clm_id": "CLM-251205",
                "ext": "MAIL-E2E-20261225-05",
                "name": "MAIL-E2E-20261225 Unusual Refund",
                "email": "mail.e2e.05@example.in",
                "sku": "DOCK-USBC",
                "val": 6750.0,
                "out_wt": 340.0,
                "in_wt": 335.0,
                "reason_cat": "Damaged in Transit",
                "reason_txt": "Unusual high refund claim vs product price discrepancy.",
                "refund_override": 19500.0,
                "upload_cust_ev": True,
                "sup_decision": "REJECTED",
            },
            {
                "cust_id": "CUST-251206",
                "ord_id": "ORD-251206",
                "clm_id": "CLM-251206",
                "ext": "MAIL-E2E-20261225-06",
                "name": "MAIL-E2E-20261225 Multi Risk",
                "email": "mail.e2e.06@example.in",
                "sku": "CAM-4K88",
                "val": 64500.0,
                "out_wt": 1180.0,
                "in_wt": 180.0,
                "reason_cat": "Empty Box Received",
                "reason_txt": "Multiple risk indicators: weight drop, repeat velocity, shared device.",
                "upload_cust_ev": True,
                "sup_decision": "REJECTED",
            },
        ]

        for idx, sc in enumerate(scenarios, start=1):
            c_res = client.post(
                "/api/v1/customers",
                headers=analyst_hdr,
                json={
                    "customer_id": sc["cust_id"],
                    "full_name": sc["name"],
                    "email": sc["email"],
                    "city": "Pune",
                    "pin_code": "411038",
                    "address_line": f"{idx} MAIL-E2E-20261225 Synthetic Lane",
                    "device_ids": ["DEV-SHARED-E2E"] if idx in (2, 6) else [f"DEV-MAIL-{idx}"],
                    "ip_addresses": ["198.51.100.77"] if idx in (2, 6) else [f"198.51.100.{10 + idx}"],
                    "is_synthetic": True,
                },
            )
            assert c_res.status_code == 201, c_res.text
            cust_ids.append(sc["cust_id"])
            if idx in (2, 6):
                test_db["customers"].update_one({"customer_id": sc["cust_id"]}, {"$set": {"total_orders": 5, "total_returns": 4, "claims_90d": 4}})

            o_res = client.post(
                "/api/v1/orders",
                headers=analyst_hdr,
                json={
                    "order_id": sc["ord_id"],
                    "customer_id": sc["cust_id"],
                    "sku": sc["sku"],
                    "order_value_inr": sc["val"],
                    "outbound_weight_grams": sc["out_wt"],
                    "delivered_at": (now - timedelta(days=2)).isoformat(),
                    "payment_method": "UPI",
                    "shipping_city": "Pune",
                    "shipping_pin": "411038",
                    "is_synthetic": True,
                },
            )
            assert o_res.status_code == 201, o_res.text
            ord_ids.append(sc["ord_id"])

            before_mail_cnt = len(dispatched_raw)
            clm_res = client.post(
                "/api/v1/claims",
                headers=analyst_hdr,
                json={
                    "claim_id": sc["clm_id"],
                    "customer_id": sc["cust_id"],
                    "order_id": sc["ord_id"],
                    "product_sku": sc["sku"],
                    "return_reason_category": sc["reason_cat"],
                    "return_reason_text": sc["reason_txt"],
                    "refund_amount_inr": sc.get("refund_override", sc["val"]),
                    "courier_inbound_weight_grams": sc["in_wt"],
                    "return_request_date": now.date().isoformat(),
                    "external_request_id": sc["ext"],
                    "is_synthetic": True,
                },
            )
            assert clm_res.status_code == 201, clm_res.text
            claim_ids.append(sc["clm_id"])

            # Verify MongoDB storage & assignment to canonical USR-DLV-01
            stored = test_db["return_claims"].find_one({"claim_id": sc["clm_id"]})
            assert stored is not None
            assert stored["assigned_delivery_agent_id"] == "USR-DLV-01"
            assert stored["assignment_email_status"] == "sent"
            assert stored["assignment_delivery_state"] == "SMTP_ACCEPTED"

            # Verify assignment email MIME & recipient envelope
            assert len(dispatched_raw) == before_mail_cnt + 1
            parsed_assign = message_from_bytes(dispatched_raw[-1], policy=policy.default)
            assert TEST_DELIVERY_EMAIL in str(parsed_assign["To"])
            assert "delivery.pune01@returnshield.in" not in str(parsed_assign["To"])
            assert parsed_assign.get("Message-ID") and parsed_assign.get("Date")

            # Delivery Agent 1 sees claim; Delivery Agent 2 is rejected (403)
            assert client.get(f"/api/v1/delivery/claims/{sc['clm_id']}", headers=dlv1_hdr).status_code == 200
            assert client.get(f"/api/v1/delivery/claims/{sc['clm_id']}", headers=dlv2_hdr).status_code == 403

            # Optional customer evidence upload
            if sc["upload_cust_ev"]:
                cust_img = _png_bytes((235, 225, 210), f"{sc['ext']} CUST PHOTO")
                assert client.post(
                    "/api/v1/evidence/upload",
                    headers=analyst_hdr,
                    data={"claim_id": sc["clm_id"], "analyst_note": "Customer uploaded photo", "evidence_category": "product_evidence"},
                    files={"file": (f"{sc['clm_id']}_cust.png", cust_img, "image/png")},
                ).status_code == 201

            # Separate Delivery Agent inspection photo + mandatory feedback
            dlv_img = _png_bytes((195, 225, 205), f"{sc['ext']} COURIER INSPECT {idx}")
            ev_up = client.post(
                f"/api/v1/delivery/claims/{sc['clm_id']}/evidence",
                headers=dlv1_hdr,
                files={"file": (f"{sc['clm_id']}_dlv.png", dlv_img, "image/png")},
            )
            assert ev_up.status_code == 201, ev_up.text
            dlv_ev_id = ev_up.json()["evidence_id"]

            fb_res = client.post(
                f"/api/v1/delivery/claims/{sc['clm_id']}/feedback",
                headers=dlv1_hdr,
                json={
                    "inspection_status": "Item Condition Verified",
                    "product_condition": "Physically Damaged" if idx in (1, 5) else "Missing Parts / Empty",
                    "packaging_condition": "Opened / Resealed" if idx in (3, 6) else "Factory Sealed",
                    "tampering_or_usage_flag": "Missing Item" if idx == 6 else "None",
                    "observations": f"MAIL-E2E-20261225 doorstep inspection for {sc['clm_id']}.",
                    "evidence_ids": [dlv_ev_id],
                },
            )
            assert fb_res.status_code == 201, fb_res.text

            # Analyst runs 7 agents & forwards -> triggers delivery-safe PDF report email
            assert client.post(f"/api/v1/investigations/run/{sc['clm_id']}", headers=analyst_hdr).status_code == 200
            fwd_res = client.post(f"/api/v1/claims/{sc['clm_id']}/forward-to-supervisor", headers=analyst_hdr, json={})
            assert fwd_res.status_code == 200
            assert len(dispatched_raw) == before_mail_cnt + 2
            parsed_rpt = message_from_bytes(dispatched_raw[-1], policy=policy.default)
            assert TEST_DELIVERY_EMAIL in str(parsed_rpt["To"])
            assert "delivery.pune01@returnshield.in" not in str(parsed_rpt["To"])
            assert parsed_rpt.get("Message-ID") and parsed_rpt.get("Date")
            has_pdf = any(p.get_content_type() == "application/pdf" for p in parsed_rpt.walk())
            assert has_pdf is True

            # Supervisor reviews & decides
            rev = client.get(f"/api/v1/supervisor/claims/{sc['clm_id']}", headers=sup_hdr)
            assert rev.status_code == 200
            assert rev.json()["latest_delivery_feedback"]["feedback_id"] == fb_res.json()["feedback"]["feedback_id"]
            assert rev.json()["email_delivery"]["delivery_state"] == "SMTP_ACCEPTED"
            assert rev.json()["email_delivery"]["inbox_delivery_verified"] is False

            dec = client.post(
                f"/api/v1/supervisor/claims/{sc['clm_id']}/decision",
                headers=sup_hdr,
                json={"decision": sc["sup_decision"], "justification": f"MAIL-E2E-20261225 Supervisor {sc['sup_decision']} check."},
            )
            assert dec.status_code == 201
            assert test_db["return_claims"].find_one({"claim_id": sc["clm_id"]})["status"] == sc["sup_decision"]

        assert verify_audit_chain(test_db)["verified"] is True
    finally:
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
