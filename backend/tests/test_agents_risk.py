from app.risk_engine.scorer import evaluate_risk
from tests.conftest import auth_headers


def test_missing_data_never_increases_risk_or_renormalizes():
    policy = {
        "weights": {
            "behavioral_anomalies": 25,
            "graph_relationship_risk": 25,
            "visual_evidence_mismatch": 25,
            "return_frequency_velocity": 15,
            "claim_order_inconsistency": 10,
        },
        "thresholds": {"medium_risk_min": 30, "high_risk_min": 60, "critical_risk_min": 80},
    }
    res = evaluate_risk(
        claim_id="CLM-TEST-01",
        investigation_id="INV-TEST-01",
        policy=policy,
        claim_factor={"raw_score": 80.0, "is_missing": False, "summary": "High mismatch"},
        graph_factor={"raw_score": 0.0, "is_missing": True, "missing_reason": "Graph missing"},
        visual_factor={"raw_score": 0.0, "is_missing": True, "missing_reason": "Photo missing"},
        behavioral_factor={"raw_score": 0.0, "is_missing": True, "missing_reason": "Insufficient history"},
        velocity_factor={"raw_score": 0.0, "is_missing": True, "missing_reason": "Insufficient history"},
    )
    # Only claim_factor (weight 10%) is present with raw 80 -> weighted contribution MUST be 8.0, NOT renormalized to 80!
    assert res.composite_score == 8.0
    assert res.data_completeness == 10.0
    assert res.risk_category == "Low"
    assert res.calibrated_probability_available is False


def test_critical_requires_two_significant_factors_without_override():
    policy = {
        "weights": {
            "behavioral_anomalies": 25,
            "graph_relationship_risk": 25,
            "visual_evidence_mismatch": 25,
            "return_frequency_velocity": 15,
            "claim_order_inconsistency": 10,
        },
        "thresholds": {"medium_risk_min": 30, "high_risk_min": 60, "critical_risk_min": 80},
    }
    # Construct edge case where 1 factor is 100 and remaining are below 55 -> score >= 80 impossible with 25% weight,
    # so test with custom weights where one factor has 85% weight and raw 95 -> score 80.75, 1 significant factor -> capped at High!
    custom_policy = {
        "weights": {
            "behavioral_anomalies": 85,
            "graph_relationship_risk": 5,
            "visual_evidence_mismatch": 5,
            "return_frequency_velocity": 3,
            "claim_order_inconsistency": 2,
        },
        "thresholds": {"medium_risk_min": 30, "high_risk_min": 60, "critical_risk_min": 80},
    }
    res = evaluate_risk(
        claim_id="CLM-TEST-02",
        investigation_id="INV-TEST-02",
        policy=custom_policy,
        claim_factor={"raw_score": 10.0, "is_missing": False},
        graph_factor={"raw_score": 10.0, "is_missing": False},
        visual_factor={"raw_score": 10.0, "is_missing": False},
        behavioral_factor={"raw_score": 96.0, "is_missing": False},
        velocity_factor={"raw_score": 10.0, "is_missing": False},
    )
    assert res.composite_score >= 80.0
    assert res.risk_category == "High"
    assert "Capped at High" in res.critical_rule_applied


def test_insufficient_history_guardrail_on_cust_2410(client):
    hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    resp = client.get("/api/v1/claims/CLM-2093", headers=hdr)
    assert resp.status_code == 200
    execs = resp.json()["agent_executions"]
    ag04 = next(e for e in execs if e["agent_code"] == "AG-04")
    assert ag04["outputs"]["insufficient_history"] is True
    assert ag04["outputs"]["raw_score"] == 0.0
