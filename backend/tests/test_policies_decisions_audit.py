from app.audit.logger import verify_audit_chain
from tests.conftest import auth_headers


def test_policy_publish_and_audit_chain_verification(client, test_db):
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    resp = client.post(
        "/api/v1/policies",
        headers=sup_hdr,
        json={
            "description": "Pytest temporary policy revision",
            "thresholds": {
                "medium_risk_min": 30,
                "high_risk_min": 62,
                "critical_risk_min": 82,
                "high_value_claim_inr": 10000,
                "return_count_90d_trigger": 4,
                "return_ratio_trigger": 0.3,
                "default_return_window_days": 10,
                "min_orders_for_behavioral_baseline": 3,
            },
        },
    )
    assert resp.status_code == 201
    assert resp.json()["is_active"] is True

    # Verify audit chain is intact
    chain_resp = client.get("/api/v1/audit-logs/verify", headers=sup_hdr)
    assert chain_resp.status_code == 200
    assert chain_resp.json()["verified"] is True
    assert verify_audit_chain(test_db)["verified"] is True


def test_analyst_cannot_publish_policy(client):
    analyst_hdr = auth_headers(client, "rhea.kulkarni@returnshield.in", "Analyst@1234")
    resp = client.post(
        "/api/v1/policies",
        headers=analyst_hdr,
        json={"description": "Unauthorized update"},
    )
    assert resp.status_code == 403
