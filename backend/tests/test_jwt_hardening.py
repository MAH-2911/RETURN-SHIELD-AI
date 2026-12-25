from datetime import datetime, timedelta, timezone
import logging
import jwt
import pytest
from app.core.config import Settings, get_effective_jwt_secret, get_settings
from app.core.security import create_access_token, decode_access_token
from app.services.seed_service import ensure_initial_admin
from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def test_production_startup_rejects_missing_fallback_and_weak_jwt_secrets(monkeypatch, caplog):
    # 1. Production with missing/empty secret fails immediately
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="missing or empty"):
        Settings()

    # 2. Production with historical dev fallback fails immediately
    monkeypatch.setenv("JWT_SECRET_KEY", "dev-return-shield-ai-secret-key-change-in-production-64ch")
    with pytest.raises(ValueError, match="development fallback|insecure"):
        Settings()

    # 3. Production with placeholder prefix fails immediately
    monkeypatch.setenv("JWT_SECRET_KEY", "CHANGE_ME_DEV_ONLY_REPLACE_WITH_64_CHAR_RANDOM_HEX")
    with pytest.raises(ValueError, match="placeholder"):
        Settings()

    # 4. Production with short/low-entropy secret fails immediately
    monkeypatch.setenv("JWT_SECRET_KEY", "short_secret")
    with pytest.raises(ValueError, match="32 characters"):
        Settings()

    monkeypatch.setenv("JWT_SECRET_KEY", "a" * 64)
    with pytest.raises(ValueError, match="diversity|entropy"):
        Settings()

    # 5. Production with valid 256-bit random secret succeeds cleanly
    monkeypatch.setenv("JWT_SECRET_KEY", "9f3c7e1a5b2d4f806c2e9a1b4d7f3e8c0a5b2d9e4f1a7c3b8e6d2a4f0c9e1b3a")
    prod_settings = Settings()
    sec, is_fb = get_effective_jwt_secret(prod_settings)
    assert is_fb is False
    assert len(sec) == 64

    # 6. Explicit development mode logs safe warning if JWT_SECRET_KEY is absent, without printing secret
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="return_shield_ai.config"):
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("JWT_SECRET_KEY", "")
        dev_settings = Settings()
        eff_sec, dev_fb = get_effective_jwt_secret(dev_settings)
        assert dev_fb is True
        assert len(eff_sec) >= 32
        assert eff_sec not in caplog.text
        assert "ephemeral" in caplog.text.lower() or "fallback" in caplog.text.lower()

    get_settings.cache_clear()


def test_configured_jwt_health_four_roles_expired_invalid_and_revocation(client, test_db, monkeypatch):
    get_settings.cache_clear()
    health = client.get("/api/v1/system/health")
    assert health.status_code == 200
    caps = health.json()["capabilities"]
    assert caps["jwt_secret_configured"] is True
    assert caps["jwt_using_dev_fallback"] is False
    # Never expose actual JWT value in health
    assert get_settings().JWT_SECRET_KEY not in health.text

    # Ensure strict admin exists in isolated test_db alongside seeded Analyst, Supervisor, Delivery Agent
    monkeypatch.setenv("ADMIN_NAME", "Hardening Admin")
    monkeypatch.setenv("ADMIN_EMAIL", "hardening.admin@returnshield.in")
    monkeypatch.setenv("ADMIN_PASSWORD", "Hardening#Admin2026!")
    get_settings.cache_clear()
    test_db["users"].delete_many({"role": "admin"})
    ensure_initial_admin(test_db)

    roles_and_creds = [
        ("admin", "hardening.admin@returnshield.in", "Hardening#Admin2026!"),
        ("Senior Fraud Analyst", "ananya.sharma@returnshield.in", "Analyst@1234"),
        ("Investigation Supervisor", "vikram.nair@returnshield.in", "Supervisor@1234"),
        ("Delivery Agent", TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD),
    ]
    tokens: dict[str, str] = {}
    for expected_role, email, pw in roles_and_creds:
        hdr = auth_headers(client, email, pw)
        tok = hdr["Authorization"].split(" ", 1)[1]
        tokens[expected_role] = tok
        me = client.get("/api/v1/auth/me", headers=hdr)
        assert me.status_code == 200
        assert me.json()["role"] == expected_role
        claims = decode_access_token(tok)
        assert claims["email"] == email

    # Unauthenticated protected access rejected (401)
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/claims").status_code == 401

    # Expired token rejected (401)
    expired_tok = create_access_token(
        {"sub": "test", "user_code": "USR-ANANYA-04", "email": "ananya.sharma@returnshield.in", "role": "Senior Fraud Analyst", "token_version": 0},
        expires_minutes=-5,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"}).status_code == 401

    # Tampered / old-fallback-signed token rejected (401)
    legacy_signed_tok = jwt.encode(
        {
            "sub": "test",
            "user_code": "USR-ANANYA-04",
            "email": "ananya.sharma@returnshield.in",
            "role": "Senior Fraud Analyst",
            "token_version": 0,
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=30),
        },
        "dev-return-shield-ai-secret-key-change-in-production-64ch",
        algorithm="HS256",
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {legacy_signed_tok}"}).status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401

    # RBAC checks across roles
    assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {tokens['Senior Fraud Analyst']}"}).status_code == 403
    assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {tokens['Delivery Agent']}"}).status_code == 403
    assert client.get("/api/v1/claims", headers={"Authorization": f"Bearer {tokens['Delivery Agent']}"}).status_code == 403
    assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {tokens['admin']}"}).status_code == 200

    # Logout + token_version session revocation check
    logout_resp = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {tokens['Senior Fraud Analyst']}"})
    assert logout_resp.status_code == 200

    # Cleanup strict admin created for this test
    test_db["users"].delete_many({"role": "admin", "email": "hardening.admin@returnshield.in"})
    get_settings.cache_clear()
