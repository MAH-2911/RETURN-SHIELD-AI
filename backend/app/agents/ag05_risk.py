from typing import Any
from app.agents.base import BaseSpecialistAgent
from app.risk_engine.scorer import evaluate_risk


class RiskIntelligenceAgent(BaseSpecialistAgent):
    agent_code = "AG-05"
    agent_name = "Risk Intelligence Agent"
    tools_used = ["weighted_5factor_scorer", "critical_safeguard_validator"]

    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        claim = context["claim"]
        customer = context.get("customer") or {}
        policy = context["policy"]
        upstream = context["upstream_outputs"]
        claim_id = claim["claim_id"]
        inv_id = context["investigation_id"]
        ref_id = f"REF-RI-{claim_id.split('-')[-1]}"

        claim_out = upstream.get("AG-01", {})
        graph_out = upstream.get("AG-02", {})
        visual_out = upstream.get("AG-03", {})
        beh_out = upstream.get("AG-04", {})

        velocity_factor = {
            "raw_score": beh_out.get("velocity_raw_score", 0.0),
            "is_missing": beh_out.get("is_missing", False),
            "missing_reason": beh_out.get("missing_reason"),
            "summary": (
                f"{beh_out.get('claims_90d', 0)} claim(s) in 90d · "
                f"Mean latency {beh_out.get('avg_latency_days', 'N/A')}d"
            ),
            "evidence_refs": beh_out.get("evidence_refs", []),
        }

        counter_evidence: list[str] = []
        if customer.get("upi_verified"):
            counter_evidence.append("Customer primary UPI handle is verified.")
        counter_evidence.extend(claim_out.get("counter_evidence", []))
        counter_evidence.extend(beh_out.get("counter_evidence", []))

        assessment = evaluate_risk(
            claim_id=claim_id,
            investigation_id=inv_id,
            policy=policy,
            claim_factor=claim_out,
            graph_factor=graph_out,
            visual_factor=visual_out,
            behavioral_factor=beh_out,
            velocity_factor=velocity_factor,
            counter_evidence=counter_evidence,
        )

        assessment_dict = assessment.model_dump()
        findings = [{
            "finding_id": "FND-RI-01",
            "classification": "INFERRED",
            "description": (
                f"Composite heuristic risk score {assessment.composite_score}/100 ({assessment.risk_category}); "
                f"confidence {assessment.confidence}, data completeness {assessment.data_completeness}%. "
                f"{assessment.critical_rule_applied}"
            ),
            "source_ref": ref_id,
            "confidence": assessment.confidence,
        }]

        return {
            "status": "completed",
            "inputs_summary": {
                "claim_id": claim_id,
                "policy_version": policy.get("version", "POL-v4.2"),
            },
            "outputs": {
                "assessment": assessment_dict,
                "composite_score": assessment.composite_score,
                "risk_category": assessment.risk_category,
                "confidence": assessment.confidence,
                "data_completeness": assessment.data_completeness,
                "summary": findings[0]["description"],
            },
            "findings": findings,
            "evidence_refs": [ref_id],
        }
