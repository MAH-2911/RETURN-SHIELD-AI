from typing import Any
from app.agents.base import BaseSpecialistAgent
from app.ml.behavioral import run_isolation_forest_scoring


class BehavioralAnalysisAgent(BaseSpecialistAgent):
    agent_code = "AG-04"
    agent_name = "Behavioral Analysis Agent"
    tools_used = ["isolation_forest_profiler", "category_baseline_comparator", "velocity_tracker"]

    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        db = context["db"]
        claim = context["claim"]
        product = context.get("product") or {}
        policy = context.get("policy") or {}
        thresholds = policy.get("thresholds", {})

        customer_id = claim["customer_id"]
        category = product.get("category", "Consumer Electronics")
        min_orders = int(thresholds.get("min_orders_for_behavioral_baseline", 3))
        high_val = float(thresholds.get("high_value_claim_inr", 10000.0))
        ref_id = f"REF-BA-{claim['claim_id'].split('-')[-1]}"

        enable_if = bool((context.get("runtime_config") or {}).get("enable_isolation_forest", True))
        ml_res = run_isolation_forest_scoring(
            db,
            target_customer_id=customer_id,
            category=category,
            min_orders_baseline=min_orders,
            high_value_inr=high_val,
            use_isolation_forest=enable_if,
        )

        findings: list[dict[str, Any]] = []
        counter_evidence: list[str] = []

        if ml_res["insufficient_history"]:
            return {
                "status": "partial",
                "inputs_summary": {
                    "customer_id": customer_id,
                    "total_orders": ml_res["total_orders"],
                    "min_required": min_orders,
                },
                "outputs": {
                    **ml_res,
                    "raw_score": 0.0,
                    "velocity_raw_score": 0.0,
                    "is_missing": True,
                    "missing_reason": ml_res["note"],
                    "summary": ml_res["note"],
                    "evidence_refs": [ref_id],
                    "counter_evidence": [],
                },
                "findings": [{
                    "finding_id": "FND-BA-00",
                    "classification": "OBSERVED",
                    "description": ml_res["note"],
                    "source_ref": ref_id,
                    "confidence": 0.90,
                }],
                "evidence_refs": [ref_id],
                "fallback_used": True,
            }

        beh_score = float(ml_res["behavioral_factor_score"])
        vel_score = float(ml_res["velocity_factor_score"])
        ratio_pct = round(ml_res["return_to_order_ratio"] * 100.0, 1)
        base_pct = round(ml_res["category_baseline_rate"] * 100.0, 1)

        if ml_res.get("is_anomaly") or beh_score >= 50.0:
            findings.append({
                "finding_id": "FND-BA-01",
                "classification": "OBSERVED",
                "description": (
                    f"Customer return rate is {ratio_pct}% ({ml_res['total_claims']} of {ml_res['total_orders']} orders) "
                    f"vs {base_pct}% {category} baseline; 90-day claims: {ml_res['claims_90d']}."
                ),
                "source_ref": ref_id,
                "confidence": 0.87,
            })
        else:
            counter_evidence.append(
                f"Customer has {ml_res['total_orders']} orders with {ratio_pct}% return rate (within normal cohort range)."
            )
            findings.append({
                "finding_id": "FND-BA-01",
                "classification": "OBSERVED",
                "description": f"Behavioral profile normal: {ratio_pct}% return rate across {ml_res['total_orders']} orders.",
                "source_ref": ref_id,
                "confidence": 0.85,
            })

        return {
            "status": "completed",
            "inputs_summary": {
                "customer_id": customer_id,
                "total_orders": ml_res["total_orders"],
                "claims_90d": ml_res["claims_90d"],
                "model": ml_res["model"],
            },
            "outputs": {
                **ml_res,
                "raw_score": beh_score,
                "velocity_raw_score": vel_score,
                "is_missing": False,
                "summary": findings[0]["description"],
                "evidence_refs": [ref_id],
                "counter_evidence": counter_evidence,
            },
            "findings": findings,
            "evidence_refs": [ref_id],
        }
