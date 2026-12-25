from unittest.mock import patch
from app.agents.ag07_explanation import StructuredExplanationOut
from app.audit.logger import verify_audit_chain
from app.services import simulation_service
from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def test_simulation_crud_validation_execution_ai_and_fallback(client, test_db, monkeypatch):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    rhea_hdr = auth_headers(client, "rhea.kulkarni@returnshield.in", "Analyst@1234")
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    dlv_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)

    # Baseline counts of operational collections to prove zero contamination
    baseline_counts = {
        c: test_db[c].count_documents({})
        for c in ("return_claims", "customers", "orders", "evidence", "investigations", "risk_assessments", "email_deliveries")
    }

    # 1. Delivery Agent RBAC blocked (403)
    assert client.get("/api/v1/simulation", headers=dlv_hdr).status_code == 403
    assert client.post(
        "/api/v1/simulation",
        headers=dlv_hdr,
        json={
            "name": "Unauthorized Run",
            "description": "Should be rejected",
            "scenario_type": "normal_customer",
        },
    ).status_code == 403

    # 2. Reject invalid configurations
    bad_name = client.post(
        "/api/v1/simulation",
        headers=analyst_hdr,
        json={"name": "ab", "description": "Valid description", "scenario_type": "normal_customer"},
    )
    assert bad_name.status_code == 422

    bad_amt = client.post(
        "/api/v1/simulation",
        headers=analyst_hdr,
        json={
            "name": "Zero Refund Test",
            "description": "Negative or zero amount invalid",
            "scenario_type": "normal_customer",
            "refund_amount_inr": 0,
        },
    )
    assert bad_amt.status_code == 422

    bad_sku = client.post(
        "/api/v1/simulation",
        headers=analyst_hdr,
        json={
            "name": "Unknown SKU Sim",
            "description": "Invalid catalog SKU test",
            "scenario_type": "normal_customer",
            "product_sku": "NO-SUCH-SKU",
        },
    )
    assert bad_sku.status_code == 400

    # 3. Create valid saved simulation without executing immediately
    create_resp = client.post(
        "/api/v1/simulation",
        headers=analyst_hdr,
        json={
            "name": "Empty Box Camera Scenario",
            "description": "Evaluates courier weight delta and missing visual pass behavior.",
            "scenario_type": "empty_box_allegation",
            "customer_name": "Sim Buyer Alpha",
            "product_sku": "CAM-4K88",
            "refund_amount_inr": 64500.0,
            "include_evidence": False,
            "claims_90d_override": 4,
            "flagged_links_override": 2,
            "custom_notes": "Custom parcel arrived light at courier hub.",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    sim = create_resp.json()
    sim_id = sim["simulation_id"]
    assert sim["execution_status"] == "draft"
    assert sim["execution_count"] == 0
    assert sim["latest_execution"] is None

    # 4. List & detail retrieval + search
    list_resp = client.get("/api/v1/simulation?search=Camera", headers=analyst_hdr)
    assert list_resp.status_code == 200
    assert any(i["simulation_id"] == sim_id for i in list_resp.json()["items"])
    assert list_resp.json()["overview"]["total_simulations"] >= 1

    det_resp = client.get(f"/api/v1/simulation/{sim_id}", headers=analyst_hdr)
    assert det_resp.status_code == 200
    assert det_resp.json()["simulation"]["name"] == "Empty Box Camera Scenario"

    # 5. Ownership check on update/delete (another Analyst rejected 403)
    assert (
        client.patch(
            f"/api/v1/simulation/{sim_id}",
            headers=rhea_hdr,
            json={"name": "Hijacked Name"},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/simulation/{sim_id}", headers=rhea_hdr).status_code == 403

    # Update supported configuration as owner
    upd_resp = client.patch(
        f"/api/v1/simulation/{sim_id}",
        headers=analyst_hdr,
        json={"name": "Empty Box Camera Scenario v2", "refund_amount_inr": 65000.0},
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["name"] == "Empty Box Camera Scenario v2"
    assert upd_resp.json()["configuration"]["refund_amount_inr"] == 65000.0

    # 6. Execute with Gemini mocked success -> keeps authoritative risk & policy unchanged, AG-03 not_executed
    fake_gemini = StructuredExplanationOut(
        investigation_summary="Gemini narrative confirming courier weight gap and multi-factor risk.",
        key_findings=["Weight discrepancy of 82.2% flagged by AG-01.", "Graph subnet proximity flagged by AG-02."],
        suspicious_indicators=["Inbound weight 210g vs 1180g manifest."],
        supporting_evidence=["No visual photo supplied in configuration."],
        evidence_gaps=["AG-03 skipped due to include_evidence=false."],
        risk_explanation="Score strictly matches active policy weights.",
        recommended_action="Legitimate Approval",  # Should NOT override authoritative policy_justification!
        confidence_or_uncertainty="Synthetic scenario only; human review required.",
        human_review_required=True,
    )
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")
    from app.core.config import get_settings
    get_settings.cache_clear()
    test_db["system_config"].delete_many({})

    with patch("app.agents.ag07_explanation.ExplanationAgent._call_gemini", return_value=(fake_gemini, None)) as mock_gem:
        run1 = client.post(f"/api/v1/simulation/{sim_id}/run", headers=analyst_hdr)
        assert run1.status_code == 200, run1.text
        ex1 = run1.json()
        assert mock_gem.call_count == 1
        assert ex1["generation_metadata"]["explanation_source"] == "gemini"
        assert ex1["explanation_justification"]["executive_summary"]["narrative"] == fake_gemini.investigation_summary
        # Must NOT fabricate missing AG-03 findings
        ag03 = next(a for a in ex1["agent_breakdown"] if a["agent_code"] == "AG-03")
        assert ag03["status"] == "not_executed"
        assert ag03["findings"] == []
        # Policy & score must remain authoritative (not overridden by Gemini's fake action)
        pol_rec = ex1["explanation_justification"]["policy_justification"]["recommended_action"]
        assert pol_rec != "Legitimate Approval"
        assert ex1["assessment"]["composite_score"] > 0
        assert len(ex1["explanation_justification"]["alternative_outcomes"]) == 3

    # Reading stored execution must NOT re-call Gemini
    with patch("app.agents.ag07_explanation.ExplanationAgent._call_gemini") as mock_gem_again:
        stored_get = client.get(f"/api/v1/simulation/{sim_id}/executions/{ex1['execution_id']}", headers=analyst_hdr)
        assert stored_get.status_code == 200
        assert mock_gem_again.call_count == 0
        assert stored_get.json()["explanation_justification"]["executive_summary"]["narrative"] == fake_gemini.investigation_summary

    # 7. Execute second run with Gemini failure -> clean deterministic fallback
    with patch(
        "app.agents.ag07_explanation.ExplanationAgent._call_gemini",
        return_value=(None, "Gemini API rate limit or quota reached (HTTP 429); deterministic fallback used."),
    ):
        run2 = client.post(f"/api/v1/simulation/{sim_id}/run", headers=analyst_hdr)
        assert run2.status_code == 200, run2.text
        ex2 = run2.json()
        assert ex2["generation_metadata"]["explanation_source"] == "deterministic_fallback"
        assert "HTTP 429" in (ex2["generation_metadata"]["llm_error"] or "")
        # Explanation agrees identically with actual risk score
        assert str(ex2["assessment"]["composite_score"]) in ex2["explanation_justification"]["risk_score_justification"]["narrative"]
        assert ex2["explanation_justification"]["policy_justification"]["policy_version"] in ("POL-v4.2", "POL-v4.3")

    # Execution history contains both executions
    hist_resp = client.get(f"/api/v1/simulation/{sim_id}/executions", headers=analyst_hdr)
    assert hist_resp.status_code == 200
    assert len(hist_resp.json()["items"]) == 2

    # 8. Simulated engine failure -> stores status=failed without fabricated score, returns 500
    with patch("app.services.simulation_service.evaluate_risk", side_effect=RuntimeError("Simulated engine fault")):
        fail_run = client.post(f"/api/v1/simulation/{sim_id}/run", headers=analyst_hdr)
        assert fail_run.status_code == 500
    det_after_fail = client.get(f"/api/v1/simulation/{sim_id}", headers=analyst_hdr).json()
    assert det_after_fail["simulation"]["execution_status"] == "failed"
    assert det_after_fail["execution_history"][0]["status"] == "failed"
    assert det_after_fail["execution_history"][0]["assessment"] is None

    # 9. Concurrent execution guard (running lock blocks parallel run & delete with 409 Conflict)
    test_db["simulations"].update_one({"simulation_id": sim_id}, {"$set": {"execution_status": "running"}})
    assert client.post(f"/api/v1/simulation/{sim_id}/run", headers=analyst_hdr).status_code == 409
    assert client.delete(f"/api/v1/simulation/{sim_id}", headers=analyst_hdr).status_code == 409
    test_db["simulations"].update_one({"simulation_id": sim_id}, {"$set": {"execution_status": "failed"}})

    # 10. Soft delete -> excluded from active list & blocked from execution (410), Admin can restore cleanly
    del_resp = client.delete(f"/api/v1/simulation/{sim_id}", headers=analyst_hdr)
    assert del_resp.status_code == 200
    assert not any(i["simulation_id"] == sim_id for i in client.get("/api/v1/simulation", headers=analyst_hdr).json()["items"])
    assert client.post(f"/api/v1/simulation/{sim_id}/run", headers=analyst_hdr).status_code == 410

    restore_resp = client.post(f"/api/v1/simulation/{sim_id}/restore", headers=admin_hdr)
    assert restore_resp.status_code == 200
    assert restore_resp.json()["is_deleted"] is False

    # 11. Operational data isolation: ZERO synthetic claims, customers, orders, evidence, emails created
    for col, expected_cnt in baseline_counts.items():
        assert test_db[col].count_documents({}) == expected_cnt, f"Operational collection '{col}' mutated during simulation tests!"

    # 12. Audit events check & chain integrity
    sim_audits = {
        d["event_type"]
        for d in test_db["audit_logs"].find({"record_ref": sim_id})
    }
    assert {
        "SIMULATION_CREATED",
        "SIMULATION_UPDATED",
        "SIMULATION_EXECUTED",
        "SIMULATION_EXECUTION_FAILED",
        "SIMULATION_DELETED",
        "SIMULATION_RESTORED",
    }.issubset(sim_audits)
    assert verify_audit_chain(test_db)["verified"] is True
