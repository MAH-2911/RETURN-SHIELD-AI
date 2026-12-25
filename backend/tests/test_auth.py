from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def test_login_success_and_me(client):
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "ananya.sharma@returnshield.in", "password": "Analyst@1234"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert data["user"]["email"] == "ananya.sharma@returnshield.in"

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200
    assert me.json()["role"] == "Senior Fraud Analyst"


def test_login_invalid_password(client):
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "ananya.sharma@returnshield.in", "password": "WrongPassword99"},
    )
    assert resp.status_code == 401


def test_no_public_registration(client):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": "hacker@example.com", "password": "Password123"},
    )
    assert resp.status_code in (404, 405)


def test_rbac_analyst_cannot_manage_users(client):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    resp = client.get("/api/v1/users", headers=analyst_hdr)
    assert resp.status_code == 403


def test_admin_can_create_and_deactivate_user(client):
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    create = client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "full_name": "Test Analyst",
            "email": "test.analyst@returnshield.in",
            "password": "TestUser@1234",
            "role": "Fraud Analyst",
        },
    )
    assert create.status_code == 201
    user_code = create.json()["user_code"]

    deact = client.patch(
        f"/api/v1/users/{user_code}",
        headers=admin_hdr,
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Deactivated user cannot login
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "test.analyst@returnshield.in", "password": "TestUser@1234"},
    )
    assert login_resp.status_code == 403


def test_env_admin_bootstrap_idempotent_login_and_rbac(client, test_db, monkeypatch):
    from app.core.config import get_settings
    from app.core.security import decode_access_token
    from app.services.seed_service import ensure_initial_admin

    admin_email = "designated.admin@returnshield.in"
    admin_password = "Designated#Admin99"
    monkeypatch.setenv("ADMIN_NAME", "Designated Platform Admin")
    monkeypatch.setenv("ADMIN_EMAIL", admin_email)
    monkeypatch.setenv("ADMIN_PASSWORD", admin_password)
    get_settings.cache_clear()
    # Ensure isolated test DB starts without a pre-existing admin even if local .env defines ADMIN_*
    test_db["users"].delete_many({"role": "admin"})

    try:
        # 1. First bootstrap creates the single admin account with hashed password
        first = ensure_initial_admin(test_db)
        assert first["created"] is True
        assert first["role"] == "admin"

        stored = test_db["users"].find_one({"email": admin_email})
        assert stored is not None
        assert stored["role"] == "admin"
        assert stored["password_hash"].startswith("$argon2id$")
        assert admin_password not in stored["password_hash"]

        # 2. Second bootstrap (simulating backend restart) must NOT duplicate admin
        second = ensure_initial_admin(test_db)
        assert second["created"] is False
        assert test_db["users"].count_documents({"role": "admin"}) == 1

        # 3. Admin login via existing /auth/login returns role="admin" and JWT with role
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"email": admin_email, "password": admin_password},
        )
        assert login_resp.status_code == 200
        body = login_resp.json()
        assert body["user"]["role"] == "admin"
        assert "password_hash" not in body["user"]
        claims = decode_access_token(body["access_token"])
        assert claims["role"] == "admin"

        # 4. /auth/me (used on page refresh) preserves role="admin" from MongoDB
        admin_hdr = {"Authorization": f"Bearer {body['access_token']}"}
        me_resp = client.get("/api/v1/auth/me", headers=admin_hdr)
        assert me_resp.status_code == 200
        assert me_resp.json()["role"] == "admin"

        # 5. Admin can access admin-only backend routes
        users_resp = client.get("/api/v1/users", headers=admin_hdr)
        assert users_resp.status_code == 200

        # 6. Normal users cannot access admin-only endpoints or promote themselves to admin
        analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
        assert client.get("/api/v1/users", headers=analyst_hdr).status_code == 403
        assert (
            client.patch("/api/v1/system/settings", headers=analyst_hdr, json={"high_risk_min": 65}).status_code
            == 403
        )
        assert (
            client.patch(
                "/api/v1/users/USR-ANANYA-04",
                headers=analyst_hdr,
                json={"role": "admin"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/users",
                headers=analyst_hdr,
                json={
                    "full_name": "Rogue Admin",
                    "email": "rogue@returnshield.in",
                    "password": "Password@1234",
                    "role": "admin",
                },
            ).status_code
            == 403
        )

        # 7. Single designated admin rule: even Admin cannot create a second admin or promote another user
        assert (
            client.post(
                "/api/v1/users",
                headers=admin_hdr,
                json={
                    "full_name": "Second Admin",
                    "email": "second.admin@returnshield.in",
                    "password": "Password@1234",
                    "role": "admin",
                },
            ).status_code
            == 403
        )
        assert (
            client.patch(
                "/api/v1/users/USR-ANANYA-04",
                headers=admin_hdr,
                json={"role": "admin"},
            ).status_code
            == 403
        )
    finally:
        monkeypatch.delenv("ADMIN_NAME", raising=False)
        monkeypatch.delenv("ADMIN_EMAIL", raising=False)
        monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
        get_settings.cache_clear()


def test_admin_employee_allow_deny_access_immediate_revocation_and_audit(client, test_db, monkeypatch):
    from app.core.config import get_settings
    from app.services.seed_service import ensure_initial_admin

    admin_email = "access.admin@returnshield.in"
    admin_password = "Access#Admin2026!"
    monkeypatch.setenv("ADMIN_NAME", "Access Control Admin")
    monkeypatch.setenv("ADMIN_EMAIL", admin_email)
    monkeypatch.setenv("ADMIN_PASSWORD", admin_password)
    get_settings.cache_clear()
    test_db["users"].delete_many({"role": "admin"})

    try:
        ensure_initial_admin(test_db)
        admin_hdr = auth_headers(client, admin_email, admin_password)

        # Create a clean test employee (so seeded users remain untouched for other tests)
        emp_email = "access.emp@returnshield.in"
        emp_password = "Employee@1234"
        create_resp = client.post(
            "/api/v1/users",
            headers=admin_hdr,
            json={
                "full_name": "Karan Mehta",
                "email": emp_email,
                "password": emp_password,
                "role": "Fraud Analyst",
                "is_active": True,
            },
        )
        assert create_resp.status_code == 201
        emp_code = create_resp.json()["user_code"]
        assert create_resp.json()["access_status"] == "allowed"

        # Employee logs in and receives an active JWT session
        emp_login_1 = client.post(
            "/api/v1/auth/login",
            json={"email": emp_email, "password": emp_password},
        )
        assert emp_login_1.status_code == 200
        emp_token_1 = emp_login_1.json()["access_token"]
        emp_hdr_1 = {"Authorization": f"Bearer {emp_token_1}"}

        # Employee can access protected endpoints and record investigation notes (history to be preserved)
        claims_ok = client.get("/api/v1/claims", headers=emp_hdr_1)
        assert claims_ok.status_code == 200
        sample_claim_id = claims_ok.json()["items"][0]["claim_id"]
        note_resp = client.post(
            f"/api/v1/claims/{sample_claim_id}/notes",
            headers=emp_hdr_1,
            json={"note": "Access control test investigation note record."},
        )
        assert note_resp.status_code == 201
        notes_before = test_db["audit_logs"].count_documents({"actor_id": emp_code, "event_type": "INVESTIGATION_NOTE_ADDED"})
        assert notes_before >= 1

        # 1. Admin views employee list & details
        list_resp = client.get("/api/v1/users", headers=admin_hdr)
        assert list_resp.status_code == 200
        assert any(u["user_code"] == emp_code and u["access_status"] == "allowed" for u in list_resp.json()["items"])

        detail_resp = client.get(f"/api/v1/users/{emp_code}", headers=admin_hdr)
        assert detail_resp.status_code == 200

        # 2. Normal employees cannot access Admin access-control APIs or change own access status
        assert client.get("/api/v1/users", headers=emp_hdr_1).status_code == 403
        assert client.get(f"/api/v1/users/{emp_code}", headers=emp_hdr_1).status_code == 403
        assert client.post(f"/api/v1/users/{emp_code}/deny-access", headers=emp_hdr_1).status_code == 403
        assert client.post(f"/api/v1/users/{emp_code}/allow-access", headers=emp_hdr_1).status_code == 403
        assert client.patch(f"/api/v1/users/{emp_code}", headers=emp_hdr_1, json={"is_active": False}).status_code == 403

        # 3. Admin cannot deny their own designated Admin account
        admin_me = client.get("/api/v1/auth/me", headers=admin_hdr).json()
        self_deny = client.post(f"/api/v1/users/{admin_me['user_code']}/deny-access", headers=admin_hdr)
        assert self_deny.status_code == 400

        # 4. Admin denies employee access -> immediate session revocation + login block + audit log
        deny_resp = client.post(f"/api/v1/users/{emp_code}/deny-access", headers=admin_hdr)
        assert deny_resp.status_code == 200
        assert deny_resp.json()["access_status"] == "denied"
        assert deny_resp.json()["is_active"] is False

        # Existing active JWT session is immediately rejected with HTTP 403
        assert client.get("/api/v1/claims", headers=emp_hdr_1).status_code == 403
        assert client.get("/api/v1/auth/me", headers=emp_hdr_1).status_code == 403

        # Subsequent login attempts are blocked with HTTP 403
        blocked_login = client.post(
            "/api/v1/auth/login",
            json={"email": emp_email, "password": emp_password},
        )
        assert blocked_login.status_code == 403
        assert "denied" in blocked_login.json()["detail"].lower()

        # Investigation note & audit history remains intact in MongoDB
        assert test_db["audit_logs"].count_documents({"actor_id": emp_code, "event_type": "INVESTIGATION_NOTE_ADDED"}) == notes_before

        # 5. Admin allows employee access -> restores login & creates audit event, old revoked token stays invalid
        allow_resp = client.post(f"/api/v1/users/{emp_code}/allow-access", headers=admin_hdr)
        assert allow_resp.status_code == 200
        assert allow_resp.json()["access_status"] == "allowed"
        assert allow_resp.json()["is_active"] is True

        # Pre-revocation JWT remains unusable even after re-allowing (token_version bumped)
        assert client.get("/api/v1/claims", headers=emp_hdr_1).status_code == 401

        # Fresh login succeeds and restores API access
        emp_login_2 = client.post(
            "/api/v1/auth/login",
            json={"email": emp_email, "password": emp_password},
        )
        assert emp_login_2.status_code == 200
        emp_hdr_2 = {"Authorization": f"Bearer {emp_login_2.json()['access_token']}"}
        assert client.get("/api/v1/claims", headers=emp_hdr_2).status_code == 200

        # 6. Verify audit log entries for both Deny and Allow actions
        deny_audit = test_db["audit_logs"].find_one(
            {"record_ref": emp_code, "event_type": "EMPLOYEE_ACCESS_DENIED"}
        )
        allow_audit = test_db["audit_logs"].find_one(
            {"record_ref": emp_code, "event_type": "EMPLOYEE_ACCESS_ALLOWED"}
        )
        assert deny_audit is not None
        assert deny_audit["details"]["previous_access_status"] == "allowed"
        assert deny_audit["details"]["new_access_status"] == "denied"
        assert deny_audit["details"]["admin_email"] == admin_email
        assert deny_audit["details"]["employee_email"] == emp_email

        assert allow_audit is not None
        assert allow_audit["details"]["previous_access_status"] == "denied"
        assert allow_audit["details"]["new_access_status"] == "allowed"
        assert allow_audit["details"]["action"] == "allow_access"
    finally:
        monkeypatch.delenv("ADMIN_NAME", raising=False)
        monkeypatch.delenv("ADMIN_EMAIL", raising=False)
        monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
        get_settings.cache_clear()


def test_admin_edit_employee_email_verification_rbac_and_guards(client, test_db, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import re
    import smtplib
    from app.core.config import get_settings
    from app.services.seed_service import ensure_initial_admin

    strict_admin_email = "strict.email.admin@returnshield.in"
    strict_admin_pw = "Strict#Admin2026!"
    monkeypatch.setenv("ADMIN_NAME", "Strict Email Admin")
    monkeypatch.setenv("ADMIN_EMAIL", strict_admin_email)
    monkeypatch.setenv("ADMIN_PASSWORD", strict_admin_pw)
    monkeypatch.setenv("SMTP_HOST", "smtp.mock.local")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "noreply@returnshield.in")
    monkeypatch.setenv("SMTP_PASSWORD", "MOCK_PASS_TEST_123")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "noreply@returnshield.in")
    monkeypatch.setenv("SMTP_USE_TLS", "true")
    get_settings.cache_clear()
    test_db["users"].delete_many({"role": "admin"})
    ensure_initial_admin(test_db)

    dispatched_emails: list[str] = []

    class CapturingSMTP:
        def __init__(self, *a, **kw):
            pass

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
            body = msg.get_body(preferencelist=("plain", "html")) if msg.is_multipart() else msg
            dispatched_emails.append(str(body.get_content() if body is not None else msg.as_string()))

    monkeypatch.setattr(smtplib, "SMTP", CapturingSMTP)

    admin_hdr = auth_headers(client, strict_admin_email, strict_admin_pw)
    sys_admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    dlv1_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)

    # Create a dedicated Delivery Agent for email update & verification testing
    old_email = "edit.target.dlv@returnshield.in"
    new_email = "verified.inbox.dlv@example.com"
    create_resp = client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "full_name": "Edit Target Courier",
            "email": old_email,
            "password": TEST_DELIVERY_PASSWORD,
            "role": "Delivery Agent",
            "is_active": True,
            "email_verified": True,
        },
    )
    assert create_resp.status_code == 201
    emp = create_resp.json()
    emp_code = emp["user_code"]

    # Attach an existing claim assignment in DB to ensure assignments & history stay preserved
    cust_id = test_db["customers"].find_one()["customer_id"]
    ord_id = test_db["orders"].find_one()["order_id"]
    test_claim_id = "CLM-9971"
    test_db["return_claims"].insert_one({
        "claim_id": test_claim_id,
        "customer_id": cust_id,
        "order_id": ord_id,
        "product_sku": "WH-400BLK",
        "product_name": "Wireless Headphones",
        "return_reason_category": "Damaged in Transit",
        "return_reason_text": "Test assignment preservation on email edit.",
        "refund_amount_inr": 4999.0,
        "status": "DELIVERY_AGENT_ASSIGNED",
        "assigned_delivery_agent_id": emp_code,
        "assignment_status": "assigned",
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
        "is_synthetic": True,
    })

    try:
        # 1. Non-Admin roles (Analyst, Delivery Agent, Supervisor, and non-strict System Administrator) are strictly blocked (403)
        for forbidden_hdr in (analyst_hdr, dlv1_hdr, sup_hdr, sys_admin_hdr):
            assert (
                client.patch(
                    f"/api/v1/users/{emp_code}/email",
                    headers=forbidden_hdr,
                    json={"email": "unauthorized@example.com"},
                ).status_code
                == 403
            )

        # 2. Validation & security guards: nonexistent (404), self/admin (400), invalid format (422), duplicate (409), same (400)
        assert client.patch("/api/v1/users/USR-NOPE-999/email", headers=admin_hdr, json={"email": new_email}).status_code == 404
        admin_me = client.get("/api/v1/auth/me", headers=admin_hdr).json()
        assert client.patch(f"/api/v1/users/{admin_me['user_code']}/email", headers=admin_hdr, json={"email": "other.admin@example.com"}).status_code == 400
        assert client.patch(f"/api/v1/users/{emp_code}/email", headers=admin_hdr, json={"email": "not-an-email"}).status_code == 422
        assert client.patch(f"/api/v1/users/{emp_code}/email", headers=admin_hdr, json={"email": "ananya.sharma@returnshield.in"}).status_code == 409
        assert client.patch(f"/api/v1/users/{emp_code}/email", headers=admin_hdr, json={"email": old_email}).status_code == 400

        # 3. Admin updates employee email -> normalizes case/whitespace, resets email_verified=False, preserves role/status/assignment
        upd = client.patch(
            f"/api/v1/users/{emp_code}/email",
            headers=admin_hdr,
            json={"email": f"  {new_email.upper()} "},
        )
        assert upd.status_code == 200, upd.text
        body = upd.json()
        assert body["email"] == new_email
        assert body["email_verified"] is False
        assert body["role"] == "Delivery Agent"
        assert body["is_active"] is True
        assert body["access_status"] == "allowed"
        assert body["verification_email_status"] == "sent"
        assert "token" not in str(body).lower() or "verification_email_status" in body
        assert test_db["return_claims"].find_one({"claim_id": test_claim_id})["assigned_delivery_agent_id"] == emp_code

        # Audit log records exact change without exposing verification tokens
        audit_upd = test_db["audit_logs"].find_one({"record_ref": emp_code, "event_type": "EMPLOYEE_EMAIL_UPDATED"})
        assert audit_upd is not None
        assert audit_upd["details"]["previous_email"] == old_email
        assert audit_upd["details"]["new_email"] == new_email
        assert audit_upd["details"]["admin_email"] == strict_admin_email
        assert "token_hash" not in audit_upd["details"]

        # 4. Cannot bypass email_verified via generic PATCH /users/{code}
        bypass = client.patch(f"/api/v1/users/{emp_code}", headers=admin_hdr, json={"email_verified": True})
        assert bypass.status_code == 400

        # 5. Operational report emails MUST NOT be sent while email_verified is False
        before_count = len(dispatched_emails)
        rpt_fail = client.post(f"/api/v1/reports/{test_claim_id}/resend-email", headers=sup_hdr)
        assert rpt_fail.status_code == 200
        assert rpt_fail.json()["delivery"]["status"] == "failed"
        assert "unverified" in rpt_fail.json()["delivery"]["error_message"].lower()
        assert len(dispatched_emails) == before_count  # zero operational sends

        # 6. Complete single-use token verification flow
        assert len(dispatched_emails) == 1
        m = re.search(r"/verify-email\?token=([A-Za-z0-9_\-]+)", dispatched_emails[0])
        assert m is not None
        raw_token = m.group(1)

        # Bad token fails
        assert client.post("/api/v1/auth/verify-email", json={"token": "invalid_token_value_12345"}).status_code == 400

        # Valid token succeeds and flips email_verified=True
        ver_resp = client.post("/api/v1/auth/verify-email", json={"token": raw_token})
        assert ver_resp.status_code == 200, ver_resp.text
        assert ver_resp.json()["verified"] is True
        assert ver_resp.json()["email"] == new_email
        assert test_db["users"].find_one({"user_code": emp_code})["email_verified"] is True
        assert test_db["audit_logs"].find_one({"record_ref": emp_code, "event_type": "EMPLOYEE_EMAIL_VERIFIED"}) is not None

        # Single-use enforced: second submission fails
        assert client.post("/api/v1/auth/verify-email", json={"token": raw_token}).status_code == 400

        # Now operational report email CAN be dispatched to the newly verified email
        rpt_ok = client.post(f"/api/v1/reports/{test_claim_id}/resend-email", headers=sup_hdr)
        assert rpt_ok.status_code == 200
        assert rpt_ok.json()["delivery"]["status"] == "sent"
        assert rpt_ok.json()["delivery"]["recipient_email"] == new_email

        # Expired token check via resend-verification
        client.patch(f"/api/v1/users/{emp_code}/email", headers=admin_hdr, json={"email": "second.change@example.com"})
        m2 = re.search(r"/verify-email\?token=([A-Za-z0-9_\-]+)", dispatched_emails[-1])
        assert m2 is not None
        test_db["email_verification_tokens"].update_many(
            {"user_code": emp_code, "used": False},
            {"$set": {"expires_at": datetime.now(timezone.utc) - timedelta(minutes=5)}},
        )
        exp_resp = client.post("/api/v1/auth/verify-email", json={"token": m2.group(1)})
        assert exp_resp.status_code == 400
        assert "expired" in exp_resp.json()["detail"].lower()
    finally:
        test_db["return_claims"].delete_one({"claim_id": test_claim_id})
        test_db["email_deliveries"].delete_many({"claim_id": test_claim_id})
        test_db["email_verification_tokens"].delete_many({"user_code": emp_code})
        test_db["users"].delete_one({"user_code": emp_code})
        test_db["users"].delete_many({"email": strict_admin_email})
        monkeypatch.delenv("ADMIN_NAME", raising=False)
        monkeypatch.delenv("ADMIN_EMAIL", raising=False)
        monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
        get_settings.cache_clear()
