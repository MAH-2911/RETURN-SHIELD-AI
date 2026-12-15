from typing import Any
from app.agents.base import BaseSpecialistAgent
from app.policies.engine import evaluate_policy_rules


class PolicyRecommendationAgent(BaseSpecialistAgent):
    agent_code = "AG-06"
    agent_name = "Policy Recommendation Agent"
    tools_used = ["policy_rule_engine", "escalation_guardrail_checker"]

    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        db = context["db"]
        claim = context["claim"]
        order = context.get("order")
        product = context.get("product")
        policy = context["policy"]
        upstream = context["upstream_outputs"]
        claim_id = claim["claim_id"]
        ref_id = f"REF-PR-{claim_id.split('-')[-1]}"

        beh_out = upstream.get("AG-04", {})
        graph_out = upstream.get("AG-02", {})
        risk_out = upstream.get("AG-05", {})

        evidence_count = db["evidence"].count_documents({"claim_id": claim_id})
        flagged_links_count = len(graph_out.get("flagged_linked_customers", []))

        policy_eval = evaluate_policy_rules(
            policy=policy,
            claim=claim,
            order=order,
            product=product,
            behavioral_metrics=beh_out,
            composite_score=float(risk_out.get("composite_score", 0.0)),
            risk_category=str(risk_out.get("risk_category", "Low")),
            evidence_count=evidence_count,
            flagged_links_count=flagged_links_count,
        )

        findings = []
        for idx, rule in enumerate(policy_eval["triggered_rules"], start=1):
            findings.append({
                "finding_id": f"FND-PR-{idx:02d}",
                "classification": "OBSERVED",
                "description": f"[{rule['rule_code']}] {rule['message']}",
                "source_ref": ref_id,
                "confidence": 0.95,
            })

        if not findings:
            findings.append({
                "finding_id": "FND-PR-01",
                "classification": "OBSERVED",
                "description": f"No policy rule violations triggered under {policy_eval['policy_version']}.",
                "source_ref": ref_id,
                "confidence": 0.95,
            })

        return {
            "status": "completed",
            "inputs_summary": {
                "claim_id": claim_id,
                "policy_version": policy_eval["policy_version"],
                "composite_score": risk_out.get("composite_score"),
            },
            "outputs": {
                **policy_eval,
                "summary": f"Recommended action: {policy_eval['recommended_action']} ({len(policy_eval['triggered_rules'])} rule(s) triggered).",
            },
            "findings": findings,
            "evidence_refs": [ref_id],
        }
