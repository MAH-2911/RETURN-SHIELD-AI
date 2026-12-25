import base64
from email import message_from_bytes
import glob
import os
import re
import smtplib
import tempfile
import zlib
from app.audit.logger import verify_audit_chain
from app.core.config import get_settings
from app.services import email_service
from app.services.report_service import build_investigation_report
from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    """Decode ASCII85/FlateDecode ReportLab streams and extract readable literal strings."""
    chunks: list[str] = [pdf_bytes.decode("latin1", errors="ignore")]
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, flags=re.DOTALL):
        raw = m.group(1).strip()
        if raw.endswith(b"~>"):
            raw = base64.a85decode(raw[:-2])
        try:
            decompressed = zlib.decompress(raw).decode("latin1", errors="ignore")
            chunks.append(decompressed)
        except Exception:
            chunks.append(raw.decode("latin1", errors="ignore"))
    combined = "\n".join(chunks)
    literals = re.findall(r"\(([^()]*)\)", combined)
    return combined + "\n" + " ".join(literals)


def _create_claim_auto(client, hdr, *, is_synthetic: bool = True) -> dict:
    cust_resp = client.post(
        "/api/v1/customers",
        headers=hdr,
        json={
            "full_name": "Priya Nair Confidential",
            "email": "priya.private.pii@example.in",
            "phone_masked": "+91-9988776655",
            "city": "Pune",
            "pin_code": "411038",
            "address_line": "Flat 402 Secret Villa Lane",
            "device_ids": ["DEV-PRIV-991"],
            "ip_addresses": ["192.0.2.88"],
            "is_synthetic": is_synthetic,
        },
    )
    assert cust_resp.status_code == 201
    cid = cust_resp.json()["customer_id"]

    ord_resp = client.post(
        "/api/v1/orders",
        headers=hdr,
        json={
            "customer_id": cid,
            "sku": "WH-400BLK",
            "order_value_inr": 4999.0,
            "outbound_weight_grams": 520.0,
            "payment_method": "UPI",
            "shipping_city": "Pune",
            "shipping_pin": "411038",
            "is_synthetic": is_synthetic,
        },
    )
    assert ord_resp.status_code == 201
    oid = ord_resp.json()["order_id"]

    clm_resp = client.post(
        "/api/v1/claims",
        headers=hdr,
        json={
            "customer_id": cid,
            "order_id": oid,
            "return_reason_category": "Damaged in Transit",
            "return_reason_text": "Packaging crushed near corner seam during return pickup.",
            "refund_amount_inr": 4999.0,
            "courier_inbound_weight_grams": 220.0,
            "is_synthetic": is_synthetic,
        },
    )
    assert clm_resp.status_code == 201, clm_resp.text
    return clm_resp.json()


def test_email_delivery_auto_assignment_privacy_rbac_resend_and_audit(client, test_db, monkeypatch):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    dlv_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)

    monkeypatch.setenv("SMTP_HOST", "smtp.mock.local")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "noreply@returnshield.in")
    monkeypatch.setenv("SMTP_PASSWORD", "SUPER_SECRET_SMTP_APP_PASS_123")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "noreply@returnshield.in")
    monkeypatch.setenv("SMTP_FROM_NAME", "RETURN SHIELD AI")
    monkeypatch.setenv("SMTP_USE_TLS", "true")
    get_settings.cache_clear()

    sent_messages: list[bytes] = []
    login_calls: list[tuple[str, str]] = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            assert host == "smtp.mock.local"
            assert port == 587
            assert timeout > 0

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def ehlo(self):
            return (250, b"OK")

        def starttls(self):
            return (220, b"Ready")

        def login(self, user, pwd):
            login_calls.append((user, pwd))

        def send_message(self, msg):
            sent_messages.append(msg.as_bytes())

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)

    # 1. Creating a claim triggers automatic random assignment AND automatic assignment notification email WITHOUT PDF attachment
    claim = _create_claim_auto(client, analyst_hdr)
    claim_id = claim["claim_id"]
    assert claim["assigned_delivery_agent_id"] == "USR-DLV-01"
    assert len(sent_messages) == 1
    assert login_calls == [("noreply@returnshield.in", "SUPER_SECRET_SMTP_APP_PASS_123")]

    parsed_assign_email = message_from_bytes(sent_messages[0])
    assert parsed_assign_email["Subject"] == f"RETURN SHIELD AI - New Return Inspection Assignment - {claim_id}"
    assert TEST_DELIVERY_EMAIL in parsed_assign_email["To"]
    assign_body = ""
    assign_attachments = []
    for part in parsed_assign_email.walk():
        if part.get_content_type() == "text/plain":
            assign_body = part.get_payload(decode=True).decode("utf-8")
        elif part.get_content_type() == "application/pdf":
            assign_attachments.append(part)
    assert f"Claim ID: {claim_id}" in assign_body
    assert f"Order ID: {claim['order_id']}" in assign_body
    assert "Delivery Inspection Portal" in assign_body
    assert assign_attachments == []  # No investigation PDF at claim creation

    # Analyst runs 7 agents and records confidential investigation note
    assert client.post(f"/api/v1/investigations/run/{claim_id}", headers=analyst_hdr).status_code == 200
    assert client.post(
        f"/api/v1/claims/{claim_id}/notes",
        headers=analyst_hdr,
        json={"note": "CONFIDENTIAL ANALYST NOTE: suspected weight swap ring."},
    ).status_code == 201

    # Forwarding automatically generates/persists PDF AND automatically sends delivery-safe PDF email
    fwd_resp = client.post(f"/api/v1/claims/{claim_id}/forward-to-supervisor", headers=analyst_hdr, json={})
    assert fwd_resp.status_code == 200
    assert test_db["reports"].find_one({"claim_id": claim_id}) is not None
    assert len(sent_messages) == 2

    # Verify exact subject, body, and privacy-filtered PDF attachment from automatic forwarding dispatch
    parsed_email = message_from_bytes(sent_messages[1])
    assert parsed_email["Subject"] == f"RETURN SHIELD AI - Return Investigation Report - {claim_id}"
    assert TEST_DELIVERY_EMAIL in parsed_email["To"]

    body_text = ""
    pdf_attachment = b""
    for part in parsed_email.walk():
        ctype = part.get_content_type()
        if ctype == "text/plain":
            body_text = part.get_payload(decode=True).decode("utf-8")
        elif ctype == "application/pdf":
            pdf_attachment = part.get_payload(decode=True)

    assert "Dear Vikramjeet Verma," in body_text
    assert f"Claim ID: {claim_id}" in body_text
    assert f"Order ID: {claim['order_id']}" in body_text
    assert "Product: Wireless Headphones" in body_text
    assert "RETURN SHIELD AI" in body_text
    assert pdf_attachment.startswith(b"%PDF")

    # No leftover temporary PDF dispatch files
    leftover = glob.glob(os.path.join(tempfile.gettempdir(), f"rs_dispatch_{claim_id}_*.pdf"))
    assert leftover == []

    # 2. Analyst generating or exporting internal reports MUST NOT trigger Delivery Agent emails or leak resend
    assert client.post(f"/api/v1/reports/{claim_id}/generate", headers=analyst_hdr).status_code == 200
    assert client.get(f"/api/v1/reports/{claim_id}/pdf", headers=analyst_hdr).status_code == 200
    assert len(sent_messages) == 2
    assert client.post(f"/api/v1/reports/{claim_id}/resend-email", headers=analyst_hdr).status_code == 403
    assert client.post(f"/api/v1/claims/{claim_id}/retry-assignment-notification", headers=analyst_hdr).status_code == 403

    # Analyst cannot inspect delivery recipient's personal email from /reports; Supervisor can
    ana_rpt = client.get(f"/api/v1/reports/{claim_id}", headers=analyst_hdr).json()
    assert ana_rpt["email_delivery"]["recipient_email"] is None
    sup_rpt = client.get(f"/api/v1/reports/{claim_id}", headers=sup_hdr).json()
    assert sup_rpt["email_delivery"]["recipient_email"] == TEST_DELIVERY_EMAIL
    assert sup_rpt["email_delivery"]["assignment_notification"]["status"] == "sent"

    # 3. Authorized Supervisor explicit resend dispatches an updated privacy-filtered PDF
    resend = client.post(f"/api/v1/reports/{claim_id}/resend-email", headers=sup_hdr)
    assert resend.status_code == 200
    assert resend.json()["delivery"]["status"] == "sent"
    assert len(sent_messages) == 3

    # Re-verify privacy filtering AFTER confidential notes & investigation ran!
    parsed_email_2 = message_from_bytes(sent_messages[2])
    pdf_2 = b""
    for part in parsed_email_2.walk():
        if part.get_content_type() == "application/pdf":
            pdf_2 = part.get_payload(decode=True)
    pdf_text = _extract_pdf_text(pdf_2)
    assert claim_id in pdf_text
    assert claim["order_id"] in pdf_text
    assert "Vikramjeet Verma" in pdf_text
    assert "CONFIDENTIAL ANALYST NOTE" not in pdf_text
    assert "Priya Nair Confidential" not in pdf_text
    assert "priya.private.pii@example.in" not in pdf_text
    assert "DEV-PRIV-991" not in pdf_text
    assert "Composite Risk Score" not in pdf_text
    assert "AG-07" not in pdf_text
    assert "SUPER_SECRET_SMTP_APP_PASS_123" not in pdf_text

    # Duplicate automatic prevention on same report version & assignment
    report_obj = build_investigation_report(test_db, claim_id)
    dup = email_service.dispatch_delivery_agent_report(
        test_db,
        claim_id=claim_id,
        report=report_obj,
        actor={"user_code": "USR-VIKRAM-01", "email": "vikram.nair@returnshield.in"},
        trigger_mode="automatic_forwarding",
        force_resend=False,
    )
    assert dup.get("duplicate_prevented") is True
    dup_assign = email_service.dispatch_assignment_notification(
        test_db,
        claim_id=claim_id,
        actor={"user_code": "USR-VIKRAM-01", "email": "vikram.nair@returnshield.in"},
        trigger_mode="automatic_claim_creation",
        force_resend=False,
    )
    assert dup_assign.get("duplicate_prevented") is True
    assert len(sent_messages) == 3

    # Delivery Agent and unauthenticated callers blocked on reports & resend (403 / 401)
    assert client.post(f"/api/v1/reports/{claim_id}/resend-email", headers=dlv_hdr).status_code == 403
    assert client.get(f"/api/v1/reports/{claim_id}", headers=dlv_hdr).status_code == 403
    assert client.get(f"/api/v1/reports/{claim_id}/pdf", headers=dlv_hdr).status_code == 403
    assert client.post(f"/api/v1/reports/{claim_id}/resend-email").status_code == 401

    # Audit events logged and SHA-256 chain intact
    events = {e["event_type"] for e in test_db["audit_logs"].find({"record_ref": claim_id})}
    assert "ASSIGNMENT_NOTIFICATION_SENT" in events
    assert "REPORT_GENERATED" in events
    assert "EMAIL_REPORT_SENT" in events
    assert "EMAIL_REPORT_RESENT" in events
    assert verify_audit_chain(test_db)["verified"] is True
    get_settings.cache_clear()


def test_email_delivery_missing_assignment_unverified_and_smtp_failures(client, test_db, monkeypatch):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    monkeypatch.setenv("SMTP_HOST", "smtp.mock.local")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "noreply@returnshield.in")
    monkeypatch.setenv("SMTP_PASSWORD", "NEVER_LOG_THIS_PASSWORD")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "noreply@returnshield.in")
    monkeypatch.setenv("SMTP_MAX_RETRIES", "1")
    get_settings.cache_clear()

    smtp_calls = 0

    class CountingSMTP:
        def __init__(self, *a, **kw):
            nonlocal smtp_calls
            smtp_calls += 1

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, u, p):
            pass

        def send_message(self, msg):
            pass

    monkeypatch.setattr(smtplib, "SMTP", CountingSMTP)

    # 1. Missing delivery agent assignment (CLM-2074 has no assigned agent) -> recipient_not_assigned, zero SMTP calls
    r_unassigned = client.post("/api/v1/reports/CLM-2074/resend-email", headers=sup_hdr)
    assert r_unassigned.status_code == 200
    assert r_unassigned.json()["delivery"]["status"] == "recipient_not_assigned"
    assert smtp_calls == 0

    # 2. Unverified email address (temporarily assign CLM-2074 to USR-DLV-02 in DB) -> blocked, zero SMTP calls
    test_db["return_claims"].update_one({"claim_id": "CLM-2074"}, {"$set": {"assigned_delivery_agent_id": "USR-DLV-02"}})
    r_unverified = client.post("/api/v1/reports/CLM-2074/resend-email", headers=sup_hdr)
    assert r_unverified.status_code == 200
    assert r_unverified.json()["delivery"]["status"] == "failed"
    assert "unverified" in r_unverified.json()["delivery"]["error_message"].lower()
    assert smtp_calls == 0
    test_db["return_claims"].update_one({"claim_id": "CLM-2074"}, {"$set": {"assigned_delivery_agent_id": None}})

    # 3. SMTP authentication failure -> sanitized error, audit logged
    class AuthFailSMTP(CountingSMTP):
        def login(self, u, p):
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")

    monkeypatch.setattr(smtplib, "SMTP", AuthFailSMTP)
    c_auth = _create_claim_auto(client, analyst_hdr)
    claim_id = c_auth["claim_id"]
    ed_auth = test_db["email_deliveries"].find_one({"claim_id": claim_id}, sort=[("created_at", -1)])
    assert ed_auth is not None
    assert ed_auth["status"] == "failed"
    assert "authentication failed" in ed_auth["error_message"].lower()
    assert "NEVER_LOG_THIS_PASSWORD" not in ed_auth["error_message"]

    # 4. SMTP timeout -> retries up to 1+1 attempts and fails cleanly
    timeout_attempts = 0

    class TimeoutSMTP:
        def __init__(self, *a, **kw):
            nonlocal timeout_attempts
            timeout_attempts += 1
            raise TimeoutError("timed out connecting to SMTP")

    monkeypatch.setattr(smtplib, "SMTP", TimeoutSMTP)
    r_to = client.post(f"/api/v1/reports/{claim_id}/resend-email", headers=sup_hdr)
    assert r_to.status_code == 200
    assert timeout_attempts == 2
    assert r_to.json()["delivery"]["status"] == "failed"
    assert "timed out" in r_to.json()["delivery"]["error_message"].lower()

    # 5. Delivery PDF generation failure -> must NOT open SMTP
    smtp_calls_after = 0

    class FailIfCalledSMTP(CountingSMTP):
        def __init__(self, *a, **kw):
            nonlocal smtp_calls_after
            smtp_calls_after += 1

    monkeypatch.setattr(smtplib, "SMTP", FailIfCalledSMTP)
    monkeypatch.setattr(email_service, "generate_delivery_agent_pdf", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("PDF build error")))
    r_pdf_err = client.post(f"/api/v1/reports/{claim_id}/resend-email", headers=sup_hdr)
    assert r_pdf_err.status_code == 200
    assert r_pdf_err.json()["delivery"]["status"] == "failed"
    assert smtp_calls_after == 0
    assert verify_audit_chain(test_db)["verified"] is True
    get_settings.cache_clear()


def test_gmail_password_normalization_and_auth_plain_no_disconnect_masking(monkeypatch):
    # Space-grouped 16-char Gmail App Password & surrounding quotes are normalized cleanly
    assert email_service._normalize_smtp_password("smtp.gmail.com", ' "abcd efgh ijkl mnop" ') == "abcdefghijklmnop"
    # Non-Gmail host preserves internal spaces if intentionally used
    assert email_service._normalize_smtp_password("smtp.custom.local", "my pass word") == "my pass word"

    # Real smtplib.SMTP subclass advertising AUTH PLAIN raises SMTPAuthenticationError cleanly (1 attempt, NOT SMTPServerDisconnected)
    attempts_seen = 0

    class FakeRealGmailSMTP(smtplib.SMTP):
        def __init__(self, host, port, timeout=15):
            nonlocal attempts_seen
            attempts_seen += 1
            self.esmtp_features = {"starttls": "", "auth": "LOGIN PLAIN XOAUTH2"}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self, name=""):
            return (250, b"OK")

        def starttls(self, context=None):
            assert context is not None
            return (220, b"Ready")

        def auth(self, mechanism, authobject, *, initial_response_ok=True):
            assert mechanism == "PLAIN"
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")

        def login(self, user, password, *, initial_response_ok=True):
            raise AssertionError("login() fallback should not run when AUTH PLAIN is used directly")

    monkeypatch.setattr(smtplib, "SMTP", FakeRealGmailSMTP)
    from email.message import EmailMessage
    msg = EmailMessage()
    msg["Subject"] = "Test"
    msg["From"] = "a@gmail.com"
    msg["To"] = "b@example.in"
    msg.set_content("Hello")

    ok, attempts, err = email_service._send_via_smtp_with_retries(
        msg=msg,
        host="smtp.gmail.com",
        port=587,
        username="a@gmail.com",
        password="abcd efgh ijkl mno",  # 15 chars
        use_tls=True,
        timeout_sec=15.0,
        max_retries=2,
    )
    assert ok is False
    assert attempts == 1  # No retries on auth failure
    assert attempts_seen == 1
    assert "16-character Gmail App Password" in (err or "")
    assert "detected 15 chars" in (err or "")
    assert "abcd" not in (err or "")


def test_smtp_refused_recipient_headers_and_bg_failure_not_swallowed(test_db, monkeypatch):
    from email.message import EmailMessage

    class RefusingSMTP:
        def __init__(self, host, port, timeout=15):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self):
            return (250, b"OK")

        def starttls(self, context=None):
            return (220, b"Ready")

        def login(self, user, pwd):
            return (235, b"OK")

        def send_message(self, msg):
            return {"bad.recipient@example.com": (550, b"5.1.1 The email account does not exist")}

    monkeypatch.setattr(smtplib, "SMTP", RefusingSMTP)
    msg = EmailMessage()
    email_service._apply_standard_headers(
        msg,
        subject="Header & Refusal Check",
        from_name="RETURN SHIELD AI",
        from_email="sender@gmail.com",
        to_name="Courier",
        to_email="bad.recipient@example.com",
    )
    assert msg.get("Message-ID") and msg.get("Date") and msg.get("Reply-To")
    msg.set_content("Plain body")
    msg.add_alternative("<p>HTML body</p>", subtype="html")

    ok, attempts, err, meta = email_service._send_via_smtp_with_telemetry(
        msg=msg,
        host="smtp.mock.local",
        port=587,
        username="sender@gmail.com",
        password="MockPassword16Chr",
        use_tls=True,
        timeout_sec=10.0,
        max_retries=1,
    )
    assert ok is False
    assert meta["delivery_state"] == "BOUNCED"
    assert meta["smtp_code"] == 550
    assert "550" in (err or "")

    # Background task unexpected exception MUST persist assignment_email_status='failed', NOT stay pending
    test_db["return_claims"].update_one({"claim_id": "CLM-2085"}, {"$set": {"assignment_email_status": "pending"}})
    with monkeypatch.context() as mp:
        mp.setattr(email_service, "dispatch_assignment_notification", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("Simulated BG failure")))
        email_service.dispatch_assignment_notification_bg("CLM-2085", {"user_code": "USR-ANANYA-04", "email": "ananya.sharma@returnshield.in"})
    clm_after = test_db["return_claims"].find_one({"claim_id": "CLM-2085"})
    assert clm_after["assignment_email_status"] == "failed"
    assert clm_after["assignment_delivery_state"] == "FAILED"
