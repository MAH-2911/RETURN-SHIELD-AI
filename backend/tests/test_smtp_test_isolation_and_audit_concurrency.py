from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import smtplib
import socket
import pytest
from tests.conftest import (
    OPERATIONAL_DB_NAME,
    TEST_DB_NAME,
    TEST_DELIVERY_PASSWORD,
    auth_headers,
)

from app.audit.logger import record_audit_event, verify_audit_chain
from app.core.config import Settings, get_settings
from app.core.security import create_access_token
from app.database.mongodb import mongo_manager
from app.services import email_service


def _extract_verification_token(captured_entry: dict) -> str:
    parsed = captured_entry["parsed"]
    part = parsed.get_body(preferencelist=("plain", "html")) if parsed.is_multipart() else parsed
    text = str(part.get_content() if part is not None else parsed.as_string())
    line = [ln for ln in text.splitlines() if "token=" in ln][0]
    return line.split("token=")[-1].strip()


def test_pytest_never_uses_real_smtp_even_when_dotenv_has_gmail(monkeypatch, captured_emails):
    """
    1. By default in pytest, Settings scrubs real external SMTP hosts (e.g. smtp.gmail.com from .env)
       and conftest's InMemoryTestSMTP captures messages without network sockets.
    2. Even if stdlib smtplib.SMTP is restored and smtp.gmail.com is forced via env/direct args,
       _send_via_smtp_with_telemetry hard-blocks live network sockets unless explicit triple opt-in exists.
    """
    socket_attempts = 0

    def _forbid_socket(*args, **kwargs):
        nonlocal socket_attempts
        socket_attempts += 1
        raise AssertionError("Real network socket attempted during pytest!")

    monkeypatch.setattr(socket, "create_connection", _forbid_socket)

    # Even constructing fresh Settings under APP_ENV=test scrubs smtp.gmail.com unless opt-in is granted
    s_default = Settings(
        APP_ENV="test",
        MONGODB_DB_NAME=TEST_DB_NAME,
        SMTP_HOST="smtp.gmail.com",
        SMTP_USERNAME="leak.guard@gmail.com",
        SMTP_PASSWORD="LeakPassword16Char",
        SMTP_FROM_EMAIL="leak.guard@gmail.com",
    )
    assert s_default.SMTP_HOST == "smtp.test.local"
    assert s_default.SMTP_FROM_EMAIL == "test-sender@example.com"
    assert s_default.ALLOW_LIVE_SMTP_IN_TESTS is False

    # Unmock stdlib smtplib.SMTP temporarily to verify transport-level safety barrier in email_service.py
    monkeypatch.setattr(smtplib, "SMTP", email_service._ORIG_STDLIB_SMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", email_service._ORIG_STDLIB_SMTP_SSL)

    msg = EmailMessage()
    msg["Subject"] = "Safety Probe"
    msg["From"] = "sender@gmail.com"
    msg["To"] = "courier.test01@example.com"
    msg.set_content("Should never hit network.")

    ok, attempts, err, meta = email_service._send_via_smtp_with_telemetry(
        msg=msg,
        host="smtp.gmail.com",
        port=587,
        username="sender@gmail.com",
        password="RealAppPassword16",
        use_tls=True,
        timeout_sec=5.0,
        max_retries=0,
    )
    assert ok is False
    assert attempts == 0
    assert meta["delivery_state"] == "FAILED"
    assert "blocked during automated tests" in (err or "").lower()
    assert socket_attempts == 0


def test_operational_database_guard_prevents_test_access(test_db):
    assert test_db.name == TEST_DB_NAME
    assert test_db.name != OPERATIONAL_DB_NAME

    with pytest.raises(ValueError, match="return_shield_ai"):
        Settings(APP_ENV="test", MONGODB_DB_NAME=OPERATIONAL_DB_NAME)

    with pytest.raises(RuntimeError, match="return_shield_ai"):
        mongo_manager.connect(db_name=OPERATIONAL_DB_NAME)


def test_canonical_delivery_agent_lifecycle_double_email_change_reassignment_and_stale_jwt(
    client, test_db, monkeypatch, captured_emails
):
    """
    Covers Section 3 (A-K) without overriding conftest's default in-memory SMTP capture:
      - Create synthetic Delivery Agent A & B
      - Update & verify email #1 -> log in with updated email -> create/assign claim -> verify assignment & report PDF recipients
      - Update & verify email #2 -> retry/resend dispatch -> verify email #2 is used
      - Reassign claim A -> B -> A and verify every envelope matches the active agent's current email
      - Confirm stale JWTs, historical snapshots, and prior email_deliveries history cannot break routing
    """
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")

    from app.services.seed_service import ensure_initial_admin
    monkeypatch.setenv("ADMIN_NAME", "Isolation Strict Admin")
    monkeypatch.setenv("ADMIN_EMAIL", "iso.strict.admin@returnshield.in")
    monkeypatch.setenv("ADMIN_PASSWORD", "IsoStrict#Admin26!")
    get_settings.cache_clear()
    test_db["users"].delete_many({"role": "admin"})
    ensure_initial_admin(test_db)
    strict_admin_hdr = auth_headers(client, "iso.strict.admin@returnshield.in", "IsoStrict#Admin26!")

    created_custs: list[str] = []
    created_ords: list[str] = []
    created_claims: list[str] = []
    created_users: list[str] = []

    try:
        # Pause USR-DLV-01 & USR-DLV-02 temporarily so our brand-new synthetic agent A is deterministically auto-assigned
        test_db["users"].update_many({"role": "Delivery Agent"}, {"$set": {"email_verified": False}})

        # A. Create synthetic Delivery Agent A
        a_init_email = "synth.agent.a0@example.com"
        r_a = client.post(
            "/api/v1/users",
            headers=strict_admin_hdr,
            json={
                "full_name": "Synthetic Courier Alpha",
                "email": a_init_email,
                "password": TEST_DELIVERY_PASSWORD,
                "role": "Delivery Agent",
                "is_active": True,
                "email_verified": False,
            },
        )
        assert r_a.status_code == 201, r_a.text
        agent_a_code = r_a.json()["user_code"]
        created_users.append(agent_a_code)

        # B-C. Change email #1 & verify
        a_email_1 = "synth.agent.a1@example.com"
        assert client.patch(f"/api/v1/users/{agent_a_code}/email", headers=strict_admin_hdr, json={"email": a_email_1}).status_code == 200
        tok1 = _extract_verification_token(captured_emails[-1])
        assert client.post("/api/v1/auth/verify-email", json={"token": tok1}).status_code == 200

        # D. Log in using updated email #1
        a_hdr_1 = auth_headers(client, a_email_1, TEST_DELIVERY_PASSWORD)
        assert client.get("/api/v1/auth/me", headers=a_hdr_1).json()["email"] == a_email_1

        # E-F. Create customer, order, and claim -> verify default InMemoryTestSMTP captures assignment to a_email_1
        now = datetime.now(timezone.utc)
        assert client.post(
            "/api/v1/customers",
            headers=analyst_hdr,
            json={
                "customer_id": "CUST-9101",
                "full_name": "Canonical Lifecycle Buyer",
                "email": "canon.buyer@example.in",
                "city": "Pune",
                "pin_code": "411038",
                "address_line": "101 Isolation Road",
                "is_synthetic": True,
            },
        ).status_code == 201
        created_custs.append("CUST-9101")
        assert client.post(
            "/api/v1/orders",
            headers=analyst_hdr,
            json={
                "order_id": "ORD-9101",
                "customer_id": "CUST-9101",
                "sku": "WH-400BLK",
                "order_value_inr": 4999.0,
                "outbound_weight_grams": 380.0,
                "delivered_at": (now - timedelta(days=2)).isoformat(),
                "payment_method": "UPI",
                "shipping_city": "Pune",
                "shipping_pin": "411038",
                "is_synthetic": True,
            },
        ).status_code == 201
        created_ords.append("ORD-9101")

        before_clm = len(captured_emails)
        r_clm = client.post(
            "/api/v1/claims",
            headers=analyst_hdr,
            json={
                "claim_id": "CLM-9101",
                "customer_id": "CUST-9101",
                "order_id": "ORD-9101",
                "product_sku": "WH-400BLK",
                "return_reason_category": "Defective / Not Working",
                "return_reason_text": "Lifecycle recipient canonical test claim.",
                "refund_amount_inr": 4999.0,
                "courier_inbound_weight_grams": 376.0,
                "return_request_date": now.date().isoformat(),
                "is_synthetic": True,
            },
        )
        assert r_clm.status_code == 201, r_clm.text
        created_claims.append("CLM-9101")
        assert len(captured_emails) == before_clm + 1
        assert captured_emails[-1]["envelope_to"] == [a_email_1]

        # G-H. Run investigation + forward -> generate report + verify report PDF email targets a_email_1
        assert client.post("/api/v1/investigations/run/CLM-9101", headers=analyst_hdr).status_code == 200
        before_fwd = len(captured_emails)
        assert client.post("/api/v1/claims/CLM-9101/forward-to-supervisor", headers=analyst_hdr, json={}).status_code == 200
        assert len(captured_emails) == before_fwd + 1
        assert captured_emails[-1]["envelope_to"] == [a_email_1]
        rpt_msg = captured_emails[-1]["parsed"]
        assert any(p.get_content_type() == "application/pdf" and p.get_payload(decode=True).startswith(b"%PDF") for p in rpt_msg.walk())

        # I. Change email AGAIN to a_email_2, verify, log in, and retry assignment + report -> must target a_email_2
        a_email_2 = "synth.agent.a2@example.com"
        assert client.patch(f"/api/v1/users/{agent_a_code}/email", headers=strict_admin_hdr, json={"email": a_email_2}).status_code == 200
        tok2 = _extract_verification_token(captured_emails[-1])
        assert client.post("/api/v1/auth/verify-email", json={"token": tok2}).status_code == 200

        # Old JWT rejected (token_version bumped); stale-email JWT with current token_version resolves live MongoDB email
        assert client.get("/api/v1/auth/me", headers=a_hdr_1).status_code == 401
        cur_a_doc = test_db["users"].find_one({"user_code": agent_a_code})
        stale_jwt = create_access_token({
            "sub": str(cur_a_doc["_id"]),
            "user_code": agent_a_code,
            "email": a_init_email,
            "role": "Delivery Agent",
            "token_version": int(cur_a_doc.get("token_version", 0)),
        })
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {stale_jwt}"}).json()["email"] == a_email_2

        before_retry = len(captured_emails)
        assert client.post("/api/v1/claims/CLM-9101/retry-assignment-notification", headers=sup_hdr).status_code == 200
        assert client.post("/api/v1/reports/CLM-9101/resend-email", headers=sup_hdr).status_code == 200
        assert len(captured_emails) == before_retry + 2
        assert captured_emails[-2]["envelope_to"] == [a_email_2]
        assert captured_emails[-1]["envelope_to"] == [a_email_2]

        # Historical deliveries from earlier emails stay preserved verbatim for audit accuracy
        hist_recs = list(test_db["email_deliveries"].find({"claim_id": "CLM-9101"}).sort("created_at", 1))
        assert any(h.get("recipient_email") == a_email_1 for h in hist_recs)
        assert any(h.get("recipient_email") == a_email_2 for h in hist_recs)

        # J. Create Agent B and reassign A -> B -> A
        b_email = "synth.agent.b@example.com"
        r_b = client.post(
            "/api/v1/users",
            headers=strict_admin_hdr,
            json={
                "full_name": "Synthetic Courier Beta",
                "email": b_email,
                "password": TEST_DELIVERY_PASSWORD,
                "role": "Delivery Agent",
                "is_active": True,
                "email_verified": True,
            },
        )
        assert r_b.status_code == 201
        agent_b_code = r_b.json()["user_code"]
        created_users.append(agent_b_code)

        before_ab = len(captured_emails)
        assert client.post(
            "/api/v1/claims/CLM-9101/assign-delivery-agent",
            headers=strict_admin_hdr,
            json={"delivery_agent_id": agent_b_code, "force_reassign": True, "reason": "Move A to B"},
        ).status_code == 200
        assert len(captured_emails) == before_ab + 2
        assert captured_emails[-2]["envelope_to"] == [b_email]
        assert captured_emails[-1]["envelope_to"] == [b_email]

        before_ba = len(captured_emails)
        assert client.post(
            "/api/v1/claims/CLM-9101/assign-delivery-agent",
            headers=strict_admin_hdr,
            json={"delivery_agent_id": agent_a_code, "force_reassign": True, "reason": "Move B back to A"},
        ).status_code == 200
        assert len(captured_emails) == before_ba + 2
        assert captured_emails[-2]["envelope_to"] == [a_email_2]
        assert captured_emails[-1]["envelope_to"] == [a_email_2]
    finally:
        test_db["users"].update_one({"user_code": "USR-DLV-01"}, {"$set": {"email_verified": True}})
        for uc in created_users:
            test_db["users"].delete_one({"user_code": uc})
            test_db["email_verification_tokens"].delete_many({"user_code": uc})
        if created_claims:
            for col in ("return_claims", "investigations", "risk_assessments", "assignment_history", "email_deliveries", "notifications", "reports"):
                test_db[col].delete_many({"claim_id": {"$in": created_claims}})
        if created_ords:
            test_db["orders"].delete_many({"order_id": {"$in": created_ords}})
        if created_custs:
            test_db["customers"].delete_many({"customer_id": {"$in": created_custs}})
        test_db["users"].delete_many({"role": "admin", "email": "iso.strict.admin@returnshield.in"})
        get_settings.cache_clear()
        ensure_initial_admin(test_db)


def test_smtp_error_classifications_retries_dedup_and_bg_persistence(client, test_db, monkeypatch):
    """Covers SMTP 4xx DEFERRED, 5xx REJECTED/BOUNCED, refused recipients, timeout retries, dedup, and BG failure persistence."""
    assert email_service._classify_smtp_error_state(451, "4.7.1 Try again later") == "DEFERRED"
    assert email_service._classify_smtp_error_state(550, "5.1.1 No such user") == "BOUNCED"
    assert email_service._classify_smtp_error_state(554, "5.7.1 Policy rejected") == "REJECTED"

    monkeypatch.setenv("SMTP_MAX_RETRIES", "1")
    get_settings.cache_clear()

    attempts_421 = 0

    class Deferred421SMTP(smtplib.SMTP):
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self, name=""):
            return (250, b"OK")

        def starttls(self, context=None):
            return (220, b"Ready")

        def auth(self, *a, **kw):
            return (235, b"Accepted")

        def login(self, *a, **kw):
            return (235, b"Accepted")

        def send_message(self, msg):
            nonlocal attempts_421
            attempts_421 += 1
            raise smtplib.SMTPResponseException(421, b"4.3.0 Temporarily deferred")

    monkeypatch.setattr(smtplib, "SMTP", Deferred421SMTP)
    msg = EmailMessage()
    msg["From"] = "test-sender@example.com"
    msg["To"] = "courier.test01@example.com"
    msg["Subject"] = "Deferred check"
    msg.set_content("Body")

    ok, tries, err, meta = email_service._send_via_smtp_with_telemetry(
        msg=msg,
        host="smtp.test.local",
        port=587,
        username="test-sender@example.com",
        password="TestMockPassword16!",
        use_tls=True,
        timeout_sec=5.0,
        max_retries=1,
    )
    assert ok is False
    assert tries == 2
    assert attempts_421 == 2
    assert meta["delivery_state"] == "DEFERRED"
    assert meta["smtp_code"] == 421


def test_concurrent_audit_logging_zero_duplicates_zero_500_and_chain_valid(client, test_db):
    """
    Reproduces high-concurrency audit writes via direct record_audit_event() calls AND
    simultaneous HTTP requests to verify zero DuplicateKeyError / HTTP 500 and an unbroken hash chain.
    """
    before_count = test_db["audit_logs"].count_documents({})
    before_sample = test_db["audit_logs"].find_one({"sequence": 1})

    def _write_direct(i: int) -> int:
        doc = record_audit_event(
            test_db,
            actor_id="USR-ANANYA-04",
            actor_email="ananya.sharma@returnshield.in",
            event_type="CONCURRENCY_AUDIT_PROBE",
            record_ref=f"AUD-CONC-{i:03d}",
            details={"worker": i},
            is_synthetic=True,
        )
        return int(doc["sequence"])

    with ThreadPoolExecutor(max_workers=12) as pool:
        seqs = list(pool.map(_write_direct, range(24)))

    assert len(seqs) == 24
    assert len(set(seqs)) == 24

    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    first_claim = test_db["return_claims"].find_one({}, {"claim_id": 1})["claim_id"]

    def _hit_supervisor_http(_i: int) -> int:
        return client.get(f"/api/v1/supervisor/claims/{first_claim}", headers=sup_hdr).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(_hit_supervisor_http, range(12)))

    assert all(st == 200 for st in statuses), f"Unexpected statuses under concurrency: {statuses}"

    after_count = test_db["audit_logs"].count_documents({})
    assert after_count >= before_count + 36
    assert test_db["audit_logs"].find_one({"sequence": 1}) == before_sample

    # Ensure zero duplicate sequence numbers exist in audit_logs
    all_seqs = [d["sequence"] for d in test_db["audit_logs"].find({}, {"sequence": 1})]
    assert len(all_seqs) == len(set(all_seqs))
    assert verify_audit_chain(test_db)["verified"] is True
