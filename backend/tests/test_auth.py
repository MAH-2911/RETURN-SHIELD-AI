from tests.conftest import auth_headers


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
