from tests.conftest import auth_headers


def test_preferences_require_authentication(client):
    get_resp = client.get("/api/v1/users/me/preferences")
    assert get_resp.status_code == 401

    patch_resp = client.patch("/api/v1/users/me/preferences", json={"theme": "light"})
    assert patch_resp.status_code == 401


def test_preferences_validation_rejects_invalid_and_extra_fields(client):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")

    invalid_theme = client.patch(
        "/api/v1/users/me/preferences",
        headers=analyst_hdr,
        json={"theme": "solarized"},
    )
    assert invalid_theme.status_code == 422

    extra_field = client.patch(
        "/api/v1/users/me/preferences",
        headers=analyst_hdr,
        json={"theme": "light", "user_code": "USR-ADMIN-01"},
    )
    assert extra_field.status_code == 422


def test_employee_theme_isolation_and_persistence(client, test_db):
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")

    # 1. Backfill / default state starts on dark theme for seeded employees
    ananya_default = client.get("/api/v1/users/me/preferences", headers=analyst_hdr)
    assert ananya_default.status_code == 200
    assert ananya_default.json()["theme"] == "dark"

    admin_default = client.get("/api/v1/users/me/preferences", headers=admin_hdr)
    assert admin_default.status_code == 200
    assert admin_default.json()["theme"] == "dark"

    # 2. Employee A (Analyst) switches to Light theme
    patch_ananya = client.patch(
        "/api/v1/users/me/preferences",
        headers=analyst_hdr,
        json={"theme": "light"},
    )
    assert patch_ananya.status_code == 200
    assert patch_ananya.json() == {"theme": "light"}

    # 3. Verify MongoDB stored preference strictly for Ananya and NOT for Admin
    ananya_doc = test_db["users"].find_one({"email": "ananya.sharma@returnshield.in"})
    admin_doc = test_db["users"].find_one({"email": "admin@returnshield.in"})
    assert ananya_doc["preferences"]["theme"] == "light"
    assert ananya_doc["preferences"]["theme_explicit"] is True
    assert admin_doc["preferences"]["theme"] == "dark"

    # 4. Employee B (Admin) still gets Dark theme via preferences endpoint & fresh login
    admin_check = client.get("/api/v1/users/me/preferences", headers=admin_hdr)
    assert admin_check.status_code == 200
    assert admin_check.json()["theme"] == "dark"

    admin_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@returnshield.in", "password": "Admin@1234"},
    )
    assert admin_login.status_code == 200
    assert admin_login.json()["user"]["preferences"]["theme"] == "dark"

    # 5. Employee A logs in again -> Light theme persists from MongoDB
    ananya_relogin = client.post(
        "/api/v1/auth/login",
        json={"email": "ananya.sharma@returnshield.in", "password": "Analyst@1234"},
    )
    assert ananya_relogin.status_code == 200
    assert ananya_relogin.json()["user"]["preferences"]["theme"] == "light"
    assert ananya_relogin.json()["user"]["preferences"]["is_default"] is False

    ananya_me = client.get("/api/v1/auth/me", headers=analyst_hdr)
    assert ananya_me.status_code == 200
    assert ananya_me.json()["preferences"]["theme"] == "light"

    # 6. Restore Ananya back to dark and verify persistence
    restore_ananya = client.patch(
        "/api/v1/users/me/preferences",
        headers=analyst_hdr,
        json={"theme": "dark"},
    )
    assert restore_ananya.status_code == 200
    assert restore_ananya.json() == {"theme": "dark"}

    ananya_after = client.get("/api/v1/users/me/preferences", headers=analyst_hdr)
    assert ananya_after.status_code == 200
    assert ananya_after.json()["theme"] == "dark"
    assert ananya_after.json()["is_default"] is False


def test_preferences_update_applies_only_to_authenticated_jwt_subject(client):
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    # Create an isolated delivery agent account for verification
    created = client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "full_name": "Theme Courier",
            "email": "theme.courier@returnshield.in",
            "password": "ThemeUser@1234",
            "role": "Delivery Agent",
        },
    )
    assert created.status_code == 201
    courier_hdr = auth_headers(client, "theme.courier@returnshield.in", "ThemeUser@1234")

    # Courier switches to light; Analyst & Admin remain untouched
    res = client.patch("/api/v1/users/me/preferences", headers=courier_hdr, json={"theme": "light"})
    assert res.status_code == 200
    assert res.json() == {"theme": "light"}

    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    assert client.get("/api/v1/users/me/preferences", headers=analyst_hdr).json()["theme"] == "dark"
    assert client.get("/api/v1/users/me/preferences", headers=admin_hdr).json()["theme"] == "dark"
