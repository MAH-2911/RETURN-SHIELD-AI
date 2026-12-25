from email import message_from_bytes, policy
from email.utils import getaddresses
import os
import secrets
import smtplib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
import pytest
from fastapi.testclient import TestClient

TEST_DB_NAME = "return_shield_ai_test"
OPERATIONAL_DB_NAME = "return_shield_ai"

os.environ["APP_ENV"] = "test"
os.environ["MONGODB_DB_NAME"] = TEST_DB_NAME
os.environ["DATABASE_NAME"] = TEST_DB_NAME
os.environ["MONGODB_TEST_DB_NAME"] = TEST_DB_NAME
os.environ["ALLOW_LIVE_SMTP_IN_TESTS"] = "false"
os.environ["LIVE_SMTP_CONFIRMATION"] = ""
os.environ["LIVE_SMTP_TEST_RECIPIENT_ALLOWLIST"] = ""

TEST_DELIVERY_NAME = "Vikramjeet Verma"
TEST_DELIVERY_EMAIL = "courier.test01@example.com"
TEST_DELIVERY_UNVERIFIED_EMAIL = "courier.test02.unverified@example.com"
TEST_DELIVERY_PASSWORD = f"TstDlv!{secrets.token_hex(6)}a9"

os.environ["DELIVERY_AGENT_NAME"] = TEST_DELIVERY_NAME
os.environ["DELIVERY_AGENT_EMAIL"] = TEST_DELIVERY_EMAIL
os.environ["DELIVERY_AGENT_PASSWORD"] = TEST_DELIVERY_PASSWORD

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.security import hash_password
from app.database.mongodb import mongo_manager
from app.main import create_app
from app.services.seed_service import seed_database


def _assert_isolated_test_database() -> None:
    """Abort test suite immediately if configuration resolves to the operational database."""
    get_settings.cache_clear()
    settings = get_settings()
    for name in (settings.MONGODB_DB_NAME, settings.MONGODB_TEST_DB_NAME, os.environ.get("MONGODB_DB_NAME")):
        clean = str(name or "").strip().lower()
        if clean == OPERATIONAL_DB_NAME or clean != TEST_DB_NAME:
            raise RuntimeError(
                f"SAFETY ABORT: Tests resolved database '{name}', expected strict isolated '{TEST_DB_NAME}' "
                f"(never '{OPERATIONAL_DB_NAME}')."
            )


_assert_isolated_test_database()


def _make_in_memory_smtp_class(sink: list[dict], *, use_ssl: bool = False):
    class InMemoryTestSMTP(smtplib.SMTP):
        def __init__(self, host="", port=0, local_hostname=None, timeout=15, source_address=None, context=None):
            self.host = host
            self.port = port
            self.timeout = timeout
            self.use_ssl = use_ssl
            self.esmtp_features = {"starttls": "", "auth": "LOGIN PLAIN"}
            self.last_data_response = (250, b"2.0.0 OK 1700000000 testqueue01 - gsmtp")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self, name=""):
            return (250, b"OK")

        def starttls(self, context=None):
            return (220, b"2.0.0 Ready to start TLS")

        def auth(self, mechanism, authobject, *, initial_response_ok=True):
            return (235, b"2.7.0 Accepted")

        def login(self, user, password, *, initial_response_ok=True):
            return (235, b"2.7.0 Accepted")

        def data(self, msg_bytes):
            qid = f"testqueue{len(sink) + 1:02d}"
            resp_bytes = f"2.0.0 OK {int(time.time())} {qid} - gsmtp".encode("utf-8")
            self.last_data_response = (250, resp_bytes)
            return self.last_data_response

        def send_message(self, msg, from_addr=None, to_addrs=None, mail_options=(), rcpt_options=()):
            raw = msg.as_bytes()
            self.data(raw)
            parsed = message_from_bytes(raw, policy=policy.default)
            envelope_to = [addr for _, addr in getaddresses([str(parsed.get("To") or "")]) if addr]
            sink.append({
                "host": self.host,
                "port": self.port,
                "use_ssl": self.use_ssl,
                "from": str(parsed.get("From") or ""),
                "to": str(parsed.get("To") or ""),
                "envelope_to": envelope_to,
                "subject": str(parsed.get("Subject") or ""),
                "message_id": str(parsed.get("Message-ID") or ""),
                "raw": raw,
                "parsed": parsed,
            })
            return {}

        def quit(self):
            return (221, b"2.0.0 Bye")

    return InMemoryTestSMTP


@pytest.fixture(autouse=True)
def isolate_test_smtp(monkeypatch):
    """
    Guarantee every pytest test executes against an in-memory mock SMTP transport by default,
    completely isolated from real Gmail credentials or external SMTP servers in `.env`.
    """
    captured: list[dict] = []
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("MONGODB_DB_NAME", TEST_DB_NAME)
    monkeypatch.setenv("DATABASE_NAME", TEST_DB_NAME)
    monkeypatch.setenv("MONGODB_TEST_DB_NAME", TEST_DB_NAME)
    monkeypatch.setenv("ALLOW_LIVE_SMTP_IN_TESTS", "false")
    monkeypatch.setenv("LIVE_SMTP_CONFIRMATION", "")
    monkeypatch.setenv("LIVE_SMTP_TEST_RECIPIENT_ALLOWLIST", "")
    monkeypatch.setenv("SMTP_HOST", "smtp.test.local")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "test-sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "TestMockPassword16!")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "test-sender@example.com")
    monkeypatch.setenv("SMTP_FROM_NAME", "RETURN SHIELD AI")
    monkeypatch.setenv("SMTP_USE_TLS", "true")
    monkeypatch.setattr(smtplib, "SMTP", _make_in_memory_smtp_class(captured, use_ssl=False))
    monkeypatch.setattr(smtplib, "SMTP_SSL", _make_in_memory_smtp_class(captured, use_ssl=True))
    get_settings.cache_clear()
    try:
        yield captured
    finally:
        get_settings.cache_clear()


@pytest.fixture
def captured_emails(isolate_test_smtp):
    return isolate_test_smtp


@pytest.fixture(scope="session")
def test_db():
    _assert_isolated_test_database()
    settings = get_settings()
    if settings.MONGODB_TEST_DB_NAME != TEST_DB_NAME or settings.MONGODB_DB_NAME == OPERATIONAL_DB_NAME:
        raise RuntimeError("Refusing to initialize test_db outside return_shield_ai_test.")
    db = mongo_manager.connect(uri=settings.MONGODB_URI, db_name=TEST_DB_NAME)
    if db.name != TEST_DB_NAME or db.name == OPERATIONAL_DB_NAME:
        raise RuntimeError(f"Connected database '{db.name}' is not isolated '{TEST_DB_NAME}'.")
    seed_database(db, force_reset=True)
    # Seed test-only secondary unverified courier for 2-agent & unverified-recipient tests
    if db["users"].find_one({"user_code": "USR-DLV-02"}, {"_id": 1}) is None:
        now = datetime.now(timezone.utc)
        db["users"].insert_one({
            "user_code": "USR-DLV-02",
            "full_name": "Karan Deshmukh",
            "email": TEST_DELIVERY_UNVERIFIED_EMAIL,
            "password_hash": hash_password(TEST_DELIVERY_PASSWORD),
            "role": "Delivery Agent",
            "is_active": True,
            "email_verified": False,
            "access_status": "allowed",
            "token_version": 0,
            "last_login": None,
            "created_at": now - timedelta(days=90),
        })
    yield db
    if mongo_manager.client is None:
        mongo_manager.connect(uri=settings.MONGODB_URI, db_name=TEST_DB_NAME)
    if TEST_DB_NAME == OPERATIONAL_DB_NAME:
        raise RuntimeError("Refusing to drop operational database.")
    mongo_manager.client.drop_database(TEST_DB_NAME)
    mongo_manager.close()


@pytest.fixture(scope="session")
def client(test_db):
    app = create_app()
    with TestClient(app) as c:
        yield c


def auth_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
