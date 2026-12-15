import os
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

os.environ["APP_ENV"] = "test"
os.environ["MONGODB_DB_NAME"] = os.environ.get("MONGODB_TEST_DB_NAME", "return_shield_ai_test")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.database.mongodb import mongo_manager
from app.main import create_app
from app.services.seed_service import seed_database


@pytest.fixture(scope="session")
def test_db():
    get_settings.cache_clear()
    settings = get_settings()
    db = mongo_manager.connect(uri=settings.MONGODB_URI, db_name=settings.MONGODB_TEST_DB_NAME)
    seed_database(db, force_reset=True)
    yield db
    if mongo_manager.client is None:
        mongo_manager.connect(uri=settings.MONGODB_URI, db_name=settings.MONGODB_TEST_DB_NAME)
    mongo_manager.client.drop_database(settings.MONGODB_TEST_DB_NAME)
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
