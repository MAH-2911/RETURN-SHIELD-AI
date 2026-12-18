from datetime import datetime, timedelta, timezone
import re
import smtplib
import pytest
from tests.conftest import auth_headers


def _extract_body_text(msg) -> str:
    if msg.is_multipart():
        body = msg.get_body(preferencelist=("plain", "html"))
        return str(body.get_content() if body is not None else msg.as_string())
    return str(msg.get_content())


@pytest.mark.parametrize(
    "bad_pw",
    [
        "Ab1!",         # shorter than 8 chars
        "weakpass1!",   # missing uppercase
        "WEAKPASS1!",   # missing lowercase
        "WeakPass!!",   # missing digit
        "WeakPass12",   # missing special char
    ],
)
def test_strong_password_policy_rejects_weak_passwords_across_all_endpoints(client, test_db, bad_pw):
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")

    # 1. Admin employee creation endpoint
    r_create = client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "full_name": "Policy Reject User",
            "email": "policy.reject@returnshield.in",
            "password": bad_pw,
            "role": "Fraud Analyst",
        },
    )
    assert r_create.status_code == 422

    # 2. Admin employee update endpoint
    r_patch = client.patch(
        "/api/v1/users/USR-RHEA-07",
        headers=admin_hdr,
        json={"password": bad_pw},
    )
    assert r_patch.status_code == 422

    # 3. Authenticated change-password endpoint
    r_change = client.post(
        "/api/v1/auth/change-password",
        headers=analyst_hdr,
        json={
            "current_password": "Analyst@1234",
            "new_password": bad_pw,
            "confirm_password": bad_pw,
        },
    )
    assert r_change.status_code == 422

    # 4. Forgot-password reset endpoint
    r_reset = client.post(
        "/api/v1/auth/reset-password",
        json={
            "reset_token": "A" * 32,
            "new_password": bad_pw,
            "confirm_password": bad_pw,
        },
    )
    assert r_reset.status_code == 422


def test_complete_otp_forgot_password_security_lifecycle_and_audit(client, test_db, monkeypatch):
    from app.core.config import get_settings
    from app.core.security import verify_password
    from app.services.password_reset_service import reset_password_recovery_rate_limits

    reset_password_recovery_rate_limits()
    captured_emails: list[dict[str, str]] = []

    class CapturingSMTP:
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
            captured_emails.append({
                "subject": str(msg["Subject"]),
                "to": str(msg["To"]),
                "text": _extract_body_text(msg),
                "raw": msg.as_string(),
            })

    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "security@returnshield.in")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "security@returnshield.in")
    get_settings.cache_clear()
    monkeypatch.setattr(smtplib, "SMTP", CapturingSMTP)

    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    target_email = "otp.recovery.user@returnshield.in"
    initial_pw = "StartPass@123"
    create_resp = client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "full_name": "OTP Test Analyst",
            "email": target_email,
            "password": initial_pw,
            "role": "Fraud Analyst",
            "is_active": True,
            "email_verified": True,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    emp_code = create_resp.json()["user_code"]

    try:
        # 1. Invalid email format rejected (422)
        assert client.post("/api/v1/auth/forgot-password", json={"email": "not-an-email"}).status_code == 422

        # 2. Unknown email returns generic response & sends ZERO emails
        unk = client.post("/api/v1/auth/forgot-password", json={"email": "nobody.unknown@returnshield.in"})
        assert unk.status_code == 200
        assert "If an account exists" in unk.json()["message"]
        assert len(captured_emails) == 0

        # 3. Unknown email ALSO enforces 60s resend cooldown (no enumeration leak)
        unk_cool = client.post("/api/v1/auth/forgot-password", json={"email": "nobody.unknown@returnshield.in"})
        assert unk_cool.status_code == 429

        # 4. Log in BEFORE reset so we can verify old JWT session is revoked after reset
        pre_login = client.post("/api/v1/auth/login", json={"email": target_email, "password": initial_pw})
        assert pre_login.status_code == 200
        old_token_hdr = {"Authorization": f"Bearer {pre_login.json()['access_token']}"}
        assert client.get("/api/v1/auth/me", headers=old_token_hdr).status_code == 200

        # 5. Request OTP for registered employee -> sends 6-digit OTP via mocked SMTP, never stored plaintext
        req1 = client.post("/api/v1/auth/forgot-password", json={"email": target_email})
        assert req1.status_code == 200
        assert "If an account exists" in req1.json()["message"]
        assert len(captured_emails) == 1
        assert captured_emails[0]["subject"] == "RETURN SHIELD AI — Password Reset Verification Code"
        m = re.search(r"\b(\d{6})\b", captured_emails[0]["text"])
        assert m is not None
        otp1 = m.group(1)

        # Verify plaintext OTP is NOT stored in MongoDB or audit logs
        otp_doc = test_db["password_reset_otps"].find_one({"email_normalized": target_email})
        assert otp_doc is not None
        assert otp_doc["otp_hash"] != otp1
        assert otp1 not in str(otp_doc)
        assert otp1 not in str(test_db["audit_logs"].find_one({"record_ref": otp_doc["reset_id"]}))

        # 6. Resend cooldown enforces 60s wait
        cool = client.post("/api/v1/auth/forgot-password", json={"email": target_email})
        assert cool.status_code == 429
        assert "wait before requesting" in cool.json()["detail"].lower()

        # 7. Wrong OTP rejected & 5 failed attempts invalidate OTP
        wrong_otp = "000000" if otp1 != "000000" else "999999"
        for i in range(4):
            bad_try = client.post("/api/v1/auth/verify-reset-otp", json={"email": target_email, "otp": wrong_otp})
            assert bad_try.status_code == 400
            assert "incorrect" in bad_try.json()["detail"].lower()
        fifth_try = client.post("/api/v1/auth/verify-reset-otp", json={"email": target_email, "otp": wrong_otp})
        assert fifth_try.status_code == 429
        assert "too many attempts" in fifth_try.json()["detail"].lower()
        # Even the previously real otp1 is now permanently locked/invalidated
        assert client.post("/api/v1/auth/verify-reset-otp", json={"email": target_email, "otp": otp1}).status_code in (400, 429)

        # 8. Issue fresh OTP after clearing cooldown -> test expiry
        reset_password_recovery_rate_limits()
        req2 = client.post("/api/v1/auth/forgot-password", json={"email": target_email})
        assert req2.status_code == 200
        otp2 = re.search(r"\b(\d{6})\b", captured_emails[-1]["text"]).group(1)
        latest_doc = test_db["password_reset_otps"].find_one({"email_normalized": target_email}, sort=[("created_at", -1)])
        test_db["password_reset_otps"].update_one(
            {"_id": latest_doc["_id"]},
            {"$set": {"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}},
        )
        exp_resp = client.post("/api/v1/auth/verify-reset-otp", json={"email": target_email, "otp": otp2})
        assert exp_resp.status_code == 400
        assert "expired" in exp_resp.json()["detail"].lower()

        # 9. Issue fresh OTP -> verify -> get single-use reset_token -> ensure cannot be used as auth JWT
        reset_password_recovery_rate_limits()
        assert client.post("/api/v1/auth/forgot-password", json={"email": target_email}).status_code == 200
        otp3 = re.search(r"\b(\d{6})\b", captured_emails[-1]["text"]).group(1)
        ver_ok = client.post("/api/v1/auth/verify-reset-otp", json={"email": target_email, "otp": otp3})
        assert ver_ok.status_code == 200
        reset_token = ver_ok.json()["reset_token"]

        # OTP cannot be reused
        assert client.post("/api/v1/auth/verify-reset-otp", json={"email": target_email, "otp": otp3}).status_code == 400

        # Reset token cannot act as Bearer auth JWT
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {reset_token}"}).status_code == 401

        # 10. Password confirmation mismatch & existing password reuse rejected without consuming reset token
        mismatch = client.post(
            "/api/v1/auth/reset-password",
            json={"reset_token": reset_token, "new_password": "NewStrong@999", "confirm_password": "Different@999"},
        )
        assert mismatch.status_code == 400

        reuse = client.post(
            "/api/v1/auth/reset-password",
            json={"reset_token": reset_token, "new_password": initial_pw, "confirm_password": initial_pw},
        )
        assert reuse.status_code == 400
        assert "current password" in reuse.json()["detail"].lower()

        # 11. Expired reset authorization rejected
        reset_doc = test_db["password_reset_otps"].find_one({"email_normalized": target_email}, sort=[("created_at", -1)])
        test_db["password_reset_otps"].update_one(
            {"_id": reset_doc["_id"]},
            {"$set": {"reset_token_expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}},
        )
        assert client.post(
            "/api/v1/auth/reset-password",
            json={"reset_token": reset_token, "new_password": "NewStrong@999", "confirm_password": "NewStrong@999"},
        ).status_code == 400

        # Restore valid expiry for completion test
        test_db["password_reset_otps"].update_one(
            {"_id": reset_doc["_id"]},
            {"$set": {"invalidated_at": None, "reset_token_expires_at": datetime.now(timezone.utc) + timedelta(minutes=10)}},
        )

        # 12. Complete reset -> updates Argon2id hash, increments token_version, audits, sends confirmation email
        new_pw = "RotatedStrong#2026"
        done = client.post(
            "/api/v1/auth/reset-password",
            json={"reset_token": reset_token, "new_password": new_pw, "confirm_password": new_pw},
        )
        assert done.status_code == 200, done.text
        assert done.json()["reset"] is True
        assert done.json()["confirmation_email_sent"] is True

        # Reset authorization cannot be reused
        assert client.post(
            "/api/v1/auth/reset-password",
            json={"reset_token": reset_token, "new_password": "AnotherStrong@888", "confirm_password": "AnotherStrong@888"},
        ).status_code == 400

        # Old JWT is immediately revoked
        assert client.get("/api/v1/auth/me", headers=old_token_hdr).status_code == 401

        # Old password rejected, new password succeeds, Argon2id hash verified
        assert client.post("/api/v1/auth/login", json={"email": target_email, "password": initial_pw}).status_code == 401
        post_login = client.post("/api/v1/auth/login", json={"email": target_email, "password": new_pw})
        assert post_login.status_code == 200
        user_after = test_db["users"].find_one({"user_code": emp_code})
        assert verify_password(new_pw, user_after["password_hash"])
        assert user_after["password_hash"].startswith("$argon2id$")

        # Confirmation email sent without password in body
        conf_mail = captured_emails[-1]
        assert conf_mail["subject"] == "RETURN SHIELD AI — Password Changed Successfully"
        assert new_pw not in conf_mail["raw"]

        # Security audit trail recorded
        assert test_db["audit_logs"].find_one({"record_ref": reset_doc["reset_id"], "event_type": "PASSWORD_RESET_COMPLETED"}) is not None

        # 13. Per-account rate limit check (5 requests max in window)
        reset_password_recovery_rate_limits()
        for attempt in range(5):
            # Advance only cooldown dict between bursts by clearing _email_last_otp_ts via monkeypatch-free wait? No, test generation bucket directly
            from app.services import password_reset_service as prs
            prs._email_last_otp_ts.pop(target_email, None)
            r_burst = client.post("/api/v1/auth/forgot-password", json={"email": target_email})
            assert r_burst.status_code == 200
        from app.services import password_reset_service as prs
        prs._email_last_otp_ts.pop(target_email, None)
        assert client.post("/api/v1/auth/forgot-password", json={"email": target_email}).status_code == 429

        # 14. Authenticated change-password works and enforces reuse prevention
        new_hdr = {"Authorization": f"Bearer {post_login.json()['access_token']}"}
        assert client.post(
            "/api/v1/auth/change-password",
            headers=new_hdr,
            json={"current_password": new_pw, "new_password": new_pw, "confirm_password": new_pw},
        ).status_code == 400
        chg_ok = client.post(
            "/api/v1/auth/change-password",
            headers=new_hdr,
            json={"current_password": new_pw, "new_password": "FinalStrong!777", "confirm_password": "FinalStrong!777"},
        )
        assert chg_ok.status_code == 200
        assert client.get("/api/v1/auth/me", headers=new_hdr).status_code == 401
        assert client.post("/api/v1/auth/login", json={"email": target_email, "password": "FinalStrong!777"}).status_code == 200
    finally:
        test_db["password_reset_otps"].delete_many({"email_normalized": target_email})
        test_db["email_deliveries"].delete_many({"recipient_email": target_email})
        test_db["users"].delete_one({"user_code": emp_code})
        reset_password_recovery_rate_limits()
        monkeypatch.delenv("SMTP_HOST", raising=False)
        monkeypatch.delenv("SMTP_PORT", raising=False)
        monkeypatch.delenv("SMTP_USERNAME", raising=False)
        monkeypatch.delenv("SMTP_PASSWORD", raising=False)
        monkeypatch.delenv("SMTP_FROM_EMAIL", raising=False)
        get_settings.cache_clear()
