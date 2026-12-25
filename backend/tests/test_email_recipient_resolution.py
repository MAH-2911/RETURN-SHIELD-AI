from datetime import datetime, timezone
from email import message_from_bytes, policy
import hashlib
import smtplib
from app.audit.logger import verify_audit_chain
from app.core.config import get_settings
from app.core.security import verify_password
from app.services import email_service
from app.services.report_service import build_investigation_report
from app.services.seed_service import ensure_delivery_agents, seed_database
from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def _setup_mock_smtp(monkeypatch, *, fail_auth: bool = False):
    monkeypatch.setenv("SMTP_HOST", "smtp.mock.local")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "noreply@returnshield.in")
    monkeypatch.setenv("SMTP_PASSWORD", "SUPER_SECRET_SMTP_APP_PASS_16")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "noreply@returnshield.in")
    monkeypatch.setenv("SMTP_FROM_NAME", "RETURN SHIELD AI")
    monkeypatch.setenv("SMTP_USE_TLS", "true")
    monkeypatch.setenv("SMTP_MAX_RETRIES", "1")
    get_settings.cache_clear()

    sent_packets: list[dict[str, object]] = []

    class MockSMTP:
        def __init__(self, host, port, timeout=15):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            return (250, b"OK")

        def starttls(self):
            return (220, b"Ready")

        def login(self, user, pwd):
            if fail_auth:
                raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Bad credentials")

        def send_message(self, msg):
            parsed = message_from_bytes(msg.as_bytes())
            sent_packets.append({
                "to": str(parsed.get("To") or ""),
                "subject": str(parsed.get("Subject") or ""),
                "raw": msg.as_bytes(),
            })

    monkeypatch.setattr(smtplib, "SMTP", MockSMTP)
    return sent_packets


def _create_synthetic_claim(client, hdr, *, suffix: str) -> dict:
    cust = client.post(
        "/api/v1/customers",
        headers=hdr,
        json={
            "full_name": f"Recipient Test Customer {suffix}",
            "email": f"cust.rcpt.{suffix.lower()}@example.in",
            "phone_masked": "+91-9811002200",
            "city": "Pune",
            "pin_code": "411001",
            "address_line": f"Plot {suffix} Synthetic Street",
            "device_ids": [f"DEV-RCPT-{suffix}"],
            "ip_addresses": ["198.51.100.12"],
            "is_synthetic": True,
        },
    )
    assert cust.status_code == 201, cust.text
    cid = cust.json()["customer_id"]

    order = client.post(
        "/api/v1/orders",
        headers=hdr,
        json={
            "customer_id": cid,
            "sku": "WH-400BLK",
            "order_value_inr": 4999.0,
            "outbound_weight_grams": 520.0,
            "payment_method": "UPI",
            "shipping_city": "Pune",
            "shipping_pin": "411001",
            "is_synthetic": True,
        },
    )
    assert order.status_code == 201, order.text
    oid = order.json()["order_id"]

    claim = client.post(
        "/api/v1/claims",
        headers=hdr,
        json={
            "customer_id": cid,
            "order_id": oid,
            "return_reason_category": "Damaged in Transit",
            "return_reason_text": f"Package damaged on seam {suffix}.",
            "refund_amount_inr": 4999.0,
            "courier_inbound_weight_grams": 240.0,
            "is_synthetic": True,
        },
    )
    assert claim.status_code == 201, claim.text
    return claim.json()


def test_email_update_assignment_existing_claims_and_identity_preservation(client, test_db, monkeypatch):
    """
    Covers requirements 1, 2, 4, 5, 7, 10, 11, 12, 14:
    - Update Delivery Agent email in MongoDB & verify via token
    - Assignment & report emails resolve updated DB email; old seeded email never selected
    - Existing claims notified previously at old email use updated email without reassignment
    - Stale report/user snapshots cannot override live MongoDB email
    - Idempotency still blocks duplicate sends to SAME new email
    - Seeding preserves updated user emails
    - Role, user_code, permissions, and password remain intact
    """
    sent = _setup_mock_smtp(monkeypatch)
    # Bootstrap strict 'admin' user required by PATCH /users/{user_code}/email
    from app.services.seed_service import ensure_initial_admin
    monkeypatch.setenv("ADMIN_NAME", "Strict Test Admin")
    monkeypatch.setenv("ADMIN_EMAIL", "strict.rcpt.admin@returnshield.in")
    monkeypatch.setenv("ADMIN_PASSWORD", "Strict#Admin2026!")
    get_settings.cache_clear()
    test_db["users"].delete_many({"role": "admin"})
    ensure_initial_admin(test_db)

    admin_hdr = auth_headers(client, "strict.rcpt.admin@returnshield.in", "Strict#Admin2026!")
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")

    # Ensure baseline USR-DLV-01 starts at seeded address
    before_user = test_db["users"].find_one({"user_code": "USR-DLV-01"})
    assert before_user is not None
    old_hash = before_user["password_hash"]

    # Create Claim 1 while email is still TEST_DELIVERY_EMAIL (existing claim prior to email update)
    c1 = _create_synthetic_claim(client, analyst_hdr, suffix="PRE1")
    c1_id = c1["claim_id"]
    assert len(sent) == 1
    assert TEST_DELIVERY_EMAIL in str(sent[0]["to"])

    # Also simulate pre-update investigation + forwarding report sent to old seeded email on Claim 1
    assert client.post(f"/api/v1/investigations/run/{c1_id}", headers=analyst_hdr).status_code == 200
    assert client.post(f"/api/v1/claims/{c1_id}/forward-to-supervisor", headers=analyst_hdr, json={}).status_code == 200
    assert len(sent) == 2
    assert TEST_DELIVERY_EMAIL in str(sent[1]["to"])

    # Now Admin updates USR-DLV-01's email via official PATCH endpoint
    updated_email = "vikramjeet.updated@example.com"
    upd_resp = client.patch(
        "/api/v1/users/USR-DLV-01/email",
        headers=admin_hdr,
        json={"email": updated_email},
    )
    assert upd_resp.status_code == 200, upd_resp.text
    assert upd_resp.json()["email"] == updated_email
    assert upd_resp.json()["email_verified"] is False
    assert upd_resp.json()["role"] == "Delivery Agent"
    assert upd_resp.json()["user_code"] == "USR-DLV-01"
    # Verification link email was dispatched to the new email (sent[2])
    assert len(sent) == 3
    assert updated_email in str(sent[2]["to"])

    # Capture raw verification token from email body and verify email via official endpoint
    ver_parsed = message_from_bytes(sent[2]["raw"], policy=policy.default)
    ver_part = ver_parsed.get_body(preferencelist=("plain", "html")) if ver_parsed.is_multipart() else ver_parsed
    raw_ver_email = str(ver_part.get_content() if ver_part is not None else ver_parsed.as_string())
    token_line = [ln for ln in raw_ver_email.splitlines() if "token=" in ln][0]
    raw_token = token_line.split("token=")[-1].strip()
    ver_resp = client.post("/api/v1/auth/verify-email", json={"token": raw_token})
    assert ver_resp.status_code == 200, ver_resp.text
    assert ver_resp.json()["verified"] is True

    # Role, user_code, password_hash, permissions preserved; old email rejected, new email logs in
    after_user = test_db["users"].find_one({"user_code": "USR-DLV-01"})
    assert after_user is not None
    assert after_user["email"] == updated_email
    assert after_user["password_hash"] == old_hash
    assert after_user["role"] == "Delivery Agent"
    assert after_user["email_verified"] is True
    assert client.post("/api/v1/auth/login", json={"email": TEST_DELIVERY_EMAIL, "password": TEST_DELIVERY_PASSWORD}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": updated_email, "password": TEST_DELIVERY_PASSWORD}).status_code == 200

    # Existing claim summary MUST now display the updated MongoDB email (never old seeded email) and pending status
    c1_sup_report = client.get(f"/api/v1/reports/{c1_id}", headers=sup_hdr).json()
    assert c1_sup_report["email_delivery"]["recipient_email"] == updated_email
    assert c1_sup_report["email_delivery"]["status"] == "pending"
    assert c1_sup_report["email_delivery"]["assignment_notification"]["recipient_email"] == updated_email

    # Existing claim dispatches to NEW email WITHOUT requiring reassignment (even with force_resend=False and stale claim snapshot)
    stale_snapshot_report = build_investigation_report(test_db, c1_id)
    stale_snapshot_report["claim"] = {
        **stale_snapshot_report["claim"],
        "assigned_delivery_agent_id": "USR-DLV-01",
        "assigned_delivery_agent_email": TEST_DELIVERY_EMAIL,
    }
    r_existing = email_service.dispatch_delivery_agent_report(
        test_db,
        claim_id=c1_id,
        report=stale_snapshot_report,
        actor={"user_code": "USR-VIKRAM-01", "email": "vikram.nair@returnshield.in"},
        trigger_mode="automatic_forwarding",
        force_resend=False,
    )
    assert r_existing["status"] == "sent"
    assert r_existing["recipient_email"] == updated_email
    assert updated_email in str(sent[3]["to"])
    assert TEST_DELIVERY_EMAIL not in str(sent[3]["to"])

    # Duplicate automatic resend to SAME new email is still prevented
    dup = email_service.dispatch_delivery_agent_report(
        test_db,
        claim_id=c1_id,
        report=stale_snapshot_report,
        actor={"user_code": "USR-VIKRAM-01", "email": "vikram.nair@returnshield.in"},
        trigger_mode="automatic_forwarding",
        force_resend=False,
    )
    assert dup.get("duplicate_prevented") is True
    assert len(sent) == 4

    # New claim auto-assignment sends to UPDATED email, never old seeded email
    c2 = _create_synthetic_claim(client, analyst_hdr, suffix="POST2")
    assert c2["assigned_delivery_agent_id"] == "USR-DLV-01"
    assert len(sent) == 5
    assert updated_email in str(sent[4]["to"])
    assert TEST_DELIVERY_EMAIL not in str(sent[4]["to"])

    # Seed helpers MUST NOT overwrite updated real/test email
    ensure_res = ensure_delivery_agents(test_db)
    assert ensure_res["created"] is False
    seed_res = seed_database(test_db, force_reset=False)
    assert seed_res["seeded"] is False
    # Even if return_claims is temporarily absent in another partial state, seed loop skips existing users
    persisted = test_db["users"].find_one({"user_code": "USR-DLV-01"})
    assert persisted is not None and persisted["email"] == updated_email

    # Restore seeded USR-DLV-01 email in isolated test_db for downstream test suites cleanly
    test_db["users"].update_one(
        {"user_code": "USR-DLV-01"},
        {"$set": {"email": TEST_DELIVERY_EMAIL, "email_verified": True}},
    )
    test_db["email_deliveries"].update_many(
        {"recipient_agent_id": "USR-DLV-01"},
        {"$set": {"dedup_active": False}},
    )
    test_db["users"].delete_many({"role": "admin", "email": "strict.rcpt.admin@returnshield.in"})
    assert verify_audit_chain(test_db)["verified"] is True
    get_settings.cache_clear()


def test_reassignment_supervisor_notification_and_missing_invalid_email_guards(client, test_db, monkeypatch):
    """
    Covers requirements 3, 6, 8, 9, 11, 13:
    - Reassignment notification uses newly assigned agent's live MongoDB email
    - Supervisor notification resolves current Supervisor email from MongoDB
    - Missing or invalid email fails safely without calling SMTP
    - Cached/stale target_email passed into verification/OTP helpers is overridden by live DB
    - SMTP failure records status='failed' cleanly without masking
    """
    sent = _setup_mock_smtp(monkeypatch, fail_auth=False)
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")

    # Save USR-DLV-02 original unverified state to restore after test
    orig_dlv2 = test_db["users"].find_one({"user_code": "USR-DLV-02"})
    assert orig_dlv2 is not None

    # Make USR-DLV-02 active & verified with a distinct updated email for reassignment test
    reassigned_email = "dlv02.current@example.com"
    test_db["users"].update_one(
        {"user_code": "USR-DLV-02"},
        {"$set": {"email": reassigned_email, "email_verified": True, "is_active": True, "access_status": "allowed"}},
    )

    # Create claim without assignment (temporarily swap CLM-2074 ineligible or create unassigned check via force reassignment)
    test_db["return_claims"].update_one(
        {"claim_id": "CLM-2074"},
        {"$set": {"assigned_delivery_agent_id": None, "assignment_status": "delivery_assignment_pending"}},
    )
    reassign_resp = client.post(
        "/api/v1/claims/CLM-2074/assign-delivery-agent",
        headers=admin_hdr,
        json={"delivery_agent_id": "USR-DLV-02", "reason": "Reassignment regression test"},
    )
    assert reassign_resp.status_code == 200, reassign_resp.text
    assert reassign_resp.json()["assigned_delivery_agent_id"] == "USR-DLV-02"
    assert len(sent) == 1
    assert reassigned_email in str(sent[0]["to"])

    # Supervisor notification resolves live MongoDB supervisor email (even after supervisor email change)
    sup_doc = test_db["users"].find_one({"user_code": "USR-VIKRAM-01"})
    assert sup_doc is not None
    orig_sup_email = sup_doc["email"]
    test_db["users"].update_one(
        {"user_code": "USR-VIKRAM-01"},
        {"$set": {"email": "supervisor.updated@example.com"}},
    )
    sup_res = email_service.dispatch_supervisor_notification(
        test_db,
        claim_id="CLM-2074",
        supervisor_user_code="USR-VIKRAM-01",
        subject="RETURN SHIELD AI - Supervisor Forwarded Review - CLM-2074",
        message="Claim CLM-2074 forwarded for Supervisor review.",
        actor={"user_code": "USR-ANANYA-04", "email": "ananya.sharma@returnshield.in"},
    )
    assert sup_res["status"] == "sent"
    assert sup_res["recipient_email"] == "supervisor.updated@example.com"
    assert "supervisor.updated@example.com" in str(sent[1]["to"])
    test_db["users"].update_one({"user_code": "USR-VIKRAM-01"}, {"$set": {"email": orig_sup_email}})

    # Cached/stale target_email passed directly to verification helper MUST use live MongoDB email instead
    stale_doc = {"user_code": "USR-DLV-02", "full_name": "Karan Deshmukh", "email": "stale.old@example.com"}
    ver_res = email_service.create_and_send_email_verification(
        test_db,
        user_doc=stale_doc,
        target_email="stale.old@example.com",
        actor={"user_code": "USR-ADMIN-01", "email": "admin@returnshield.in"},
    )
    assert ver_res["verification_email_status"] == "sent"
    assert reassigned_email in str(sent[2]["to"])
    assert "stale.old@example.com" not in str(sent[2]["to"])

    # Missing & invalid email fail safely with zero SMTP calls
    before_count = len(sent)
    test_db["users"].update_one({"user_code": "USR-DLV-02"}, {"$set": {"email": "", "email_verified": True}})
    miss_res = email_service.dispatch_assignment_notification(
        test_db,
        claim_id="CLM-2074",
        actor={"user_code": "USR-ADMIN-01", "email": "admin@returnshield.in"},
        force_resend=True,
    )
    assert miss_res["status"] == "failed"
    assert "missing or invalid" in (miss_res.get("error_message") or "").lower()
    assert len(sent) == before_count

    test_db["users"].update_one({"user_code": "USR-DLV-02"}, {"$set": {"email": "not-an-email", "email_verified": True}})
    inv_res = email_service.dispatch_assignment_notification(
        test_db,
        claim_id="CLM-2074",
        actor={"user_code": "USR-ADMIN-01", "email": "admin@returnshield.in"},
        force_resend=True,
    )
    assert inv_res["status"] == "failed"
    assert "missing or invalid" in (inv_res.get("error_message") or "").lower()
    assert len(sent) == before_count

    # SMTP failure records failed cleanly without exposing secret password
    test_db["users"].update_one({"user_code": "USR-DLV-02"}, {"$set": {"email": reassigned_email, "email_verified": True}})
    _setup_mock_smtp(monkeypatch, fail_auth=True)
    fail_res = email_service.dispatch_assignment_notification(
        test_db,
        claim_id="CLM-2074",
        actor={"user_code": "USR-ADMIN-01", "email": "admin@returnshield.in"},
        force_resend=True,
    )
    assert fail_res["status"] == "failed"
    assert fail_res["recipient_email"] == reassigned_email
    assert "authentication failed" in (fail_res.get("error_message") or "").lower()
    assert "SUPER_SECRET_SMTP_APP_PASS_16" not in (fail_res.get("error_message") or "")

    # Restore USR-DLV-02 & CLM-2074 cleanly
    test_db["users"].update_one(
        {"user_code": "USR-DLV-02"},
        {"$set": {"email": orig_dlv2["email"], "email_verified": orig_dlv2["email_verified"]}},
    )
    test_db["return_claims"].update_one(
        {"claim_id": "CLM-2074"},
        {"$set": {"assigned_delivery_agent_id": None, "assignment_status": "delivery_assignment_pending"}},
    )
    get_settings.cache_clear()


def test_seed_database_preserves_existing_updated_users_on_partial_db(test_db):
    """Even if return_claims is empty while users exist, seed_database(force_reset=False) never overwrites updated user emails."""
    test_db["users"].update_one(
        {"user_code": "USR-DLV-01"},
        {"$set": {"email": "custom.real.agent@example.org", "email_verified": True}},
    )
    # Temporarily test non-force seed behavior on a separate lightweight in-run state check via collection count check
    saved_claims = list(test_db["return_claims"].find({}))
    test_db["return_claims"].delete_many({})
    try:
        seed_database(test_db, force_reset=False)
        usr = test_db["users"].find_one({"user_code": "USR-DLV-01"})
        assert usr is not None
        assert usr["email"] == "custom.real.agent@example.org"
    finally:
        test_db["return_claims"].delete_many({})
        if saved_claims:
            test_db["return_claims"].insert_many(saved_claims)
        test_db["users"].update_one(
            {"user_code": "USR-DLV-01"},
            {"$set": {"email": TEST_DELIVERY_EMAIL, "email_verified": True}},
        )


def test_seed_password_and_email_preservation_and_empty_db_init(client, test_db, monkeypatch):
    """
    Covers seed configuration & authentication consistency requirements:
    1. Existing Delivery Agent email, password_hash, and theme preferences remain unchanged after
       ordinary startup (ensure_delivery_agents + create_app lifespan) and partial reseeding.
    2. Password change updates canonical MongoDB record; current password logs in and old password fails.
    3. Empty database initialization without DELIVERY_AGENT_* env vars creates ZERO hardcoded/placeholder
       Delivery Agent credentials, while configured env vars initialize USR-DLV-01 with Argon2id hashing.
    4. Email idempotency does not suppress dispatch to the updated email even when an old-address lock exists.
    """
    from app.core.workflow import migrate_legacy_workflow_data
    from app.database.mongodb import ensure_indexes
    from app.services.seed_service import ensure_initial_admin

    sent = _setup_mock_smtp(monkeypatch)
    orig_user = test_db["users"].find_one({"user_code": "USR-DLV-01"})
    assert orig_user is not None

    updated_email = "dlv.changed.real@example.com"
    new_pw = "NewCourier!Pass92#"
    try:
        # Step A: Simulate Delivery Agent email & password changed + explicit light theme preference
        test_db["users"].update_one(
            {"user_code": "USR-DLV-01"},
            {"$set": {"email": updated_email, "email_verified": True, "preferences": {"theme": "light", "theme_explicit": True}}},
        )
        dlv_hdr = auth_headers(client, updated_email, TEST_DELIVERY_PASSWORD)
        chg = client.post(
            "/api/v1/auth/change-password",
            headers=dlv_hdr,
            json={
                "current_password": TEST_DELIVERY_PASSWORD,
                "new_password": new_pw,
                "confirm_password": new_pw,
            },
        )
        assert chg.status_code == 200, chg.text
        changed_doc = test_db["users"].find_one({"user_code": "USR-DLV-01"})
        assert changed_doc is not None
        expected_hash = changed_doc["password_hash"]

        # Step B: Old password rejected (401); new password logs in (200)
        assert client.post("/api/v1/auth/login", json={"email": updated_email, "password": TEST_DELIVERY_PASSWORD}).status_code == 401
        assert client.post("/api/v1/auth/login", json={"email": updated_email, "password": new_pw}).status_code == 200

        # Step C: Simulate backend startup sequence and partial database reseeding
        ensure_indexes(test_db)
        ensure_initial_admin(test_db)
        ensure_delivery_agents(test_db)
        migrate_legacy_workflow_data(test_db)
        saved_claims = list(test_db["return_claims"].find({}))
        test_db["return_claims"].delete_many({})
        try:
            seed_database(test_db, force_reset=False)
            ensure_delivery_agents(test_db)
        finally:
            test_db["return_claims"].delete_many({})
            if saved_claims:
                test_db["return_claims"].insert_many(saved_claims)

        post_restart = test_db["users"].find_one({"user_code": "USR-DLV-01"})
        assert post_restart is not None
        assert post_restart["email"] == updated_email
        assert post_restart["password_hash"] == expected_hash
        assert (post_restart.get("preferences") or {}).get("theme") == "light"
        assert client.post("/api/v1/auth/login", json={"email": updated_email, "password": new_pw}).status_code == 200
        assert client.post("/api/v1/auth/login", json={"email": updated_email, "password": TEST_DELIVERY_PASSWORD}).status_code == 401

        # Step D: Superseded old-email dedup_active=True lock on existing claim MUST NOT suppress dispatch to updated email
        test_db["email_deliveries"].insert_one({
            "delivery_id": "EML-LEGACY-LOCK",
            "claim_id": "CLM-2085",
            "notification_type": "claim_assignment",
            "idempotency_key": f"assignment:CLM-2085:USR-DLV-01:{TEST_DELIVERY_EMAIL}",
            "dedup_active": True,
            "status": "sent",
            "recipient_agent_id": "USR-DLV-01",
            "recipient_email": TEST_DELIVERY_EMAIL,
            "created_at": datetime.now(timezone.utc),
        })
        assign_res = email_service.dispatch_assignment_notification(
            test_db,
            claim_id="CLM-2085",
            actor={"user_code": "USR-ADMIN-01", "email": "admin@returnshield.in"},
            force_resend=False,
        )
        assert assign_res["status"] == "sent"
        assert assign_res["recipient_email"] == updated_email
        assert updated_email in str(sent[-1]["to"])
        assert "delivery.pune01@returnshield.in" not in str(sent[-1]["to"])

        # Step E: Empty DB behavior without DELIVERY_AGENT_* creates NO hardcoded placeholder courier;
        # setting DELIVERY_AGENT_* hashes password with Argon2id
        saved_dlvs = list(test_db["users"].find({"role": "Delivery Agent"}))
        test_db["users"].delete_many({"role": "Delivery Agent"})
        try:
            monkeypatch.setenv("DELIVERY_AGENT_EMAIL", "")
            monkeypatch.setenv("DELIVERY_AGENT_PASSWORD", "")
            get_settings.cache_clear()
            no_env = ensure_delivery_agents(test_db)
            assert no_env["created"] is False
            assert test_db["users"].count_documents({"role": "Delivery Agent"}) == 0

            env_email = "env.init.courier@example.org"
            env_pw = "EnvInit!Courier2026"
            monkeypatch.setenv("DELIVERY_AGENT_NAME", "Env Provisioned Courier")
            monkeypatch.setenv("DELIVERY_AGENT_EMAIL", env_email)
            monkeypatch.setenv("DELIVERY_AGENT_PASSWORD", env_pw)
            get_settings.cache_clear()
            yes_env = ensure_delivery_agents(test_db)
            assert yes_env["created"] is True
            created_dlv = test_db["users"].find_one({"user_code": "USR-DLV-01"})
            assert created_dlv is not None and created_dlv["email"] == env_email
            assert created_dlv["password_hash"].startswith("$argon2")
            assert verify_password(env_pw, created_dlv["password_hash"]) is True
            assert env_pw not in created_dlv["password_hash"]
        finally:
            test_db["users"].delete_many({"role": "Delivery Agent"})
            if saved_dlvs:
                test_db["users"].insert_many(saved_dlvs)
    finally:
        test_db["email_deliveries"].delete_many({"delivery_id": "EML-LEGACY-LOCK"})
        test_db["users"].update_one(
            {"user_code": "USR-DLV-01"},
            {
                "$set": {
                    "email": orig_user["email"],
                    "password_hash": orig_user["password_hash"],
                    "email_verified": orig_user.get("email_verified", True),
                    "token_version": orig_user.get("token_version", 0),
                    "preferences": orig_user.get("preferences", {}),
                }
            },
        )
        monkeypatch.setenv("DELIVERY_AGENT_NAME", "Vikramjeet Verma")
        monkeypatch.setenv("DELIVERY_AGENT_EMAIL", TEST_DELIVERY_EMAIL)
        monkeypatch.setenv("DELIVERY_AGENT_PASSWORD", TEST_DELIVERY_PASSWORD)
        get_settings.cache_clear()
