from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from pymongo.database import Database
from app.agents.ag01_claim import ClaimAnalysisAgent
from app.agents.ag02_graph import GraphInvestigationAgent
from app.agents.ag03_visual import VisualEvidenceAgent
from app.agents.ag04_behavioral import BehavioralAnalysisAgent
from app.agents.ag05_risk import RiskIntelligenceAgent
from app.agents.ag06_policy import PolicyRecommendationAgent
from app.agents.ag07_explanation import ExplanationAgent
from app.api.routes.events import publish_workflow_event
from app.audit.logger import record_audit_event
from app.core.config import resolve_runtime_config
from app.core.workflow import record_workflow_status_change


def get_active_policy(db: Database) -> dict[str, Any]:
    policy = db["policies"].find_one({"is_active": True})
    if policy:
        return policy
    return {
        "version": "POL-v4.2",
        "description": "Default Return Shield AI Policy",
        "is_active": True,
        "weights": {
            "behavioral_anomalies": 25,
            "graph_relationship_risk": 25,
            "visual_evidence_mismatch": 25,
            "return_frequency_velocity": 15,
            "claim_order_inconsistency": 10,
        },
        "thresholds": {
            "medium_risk_min": 30,
            "high_risk_min": 60,
            "critical_risk_min": 80,
            "high_value_claim_inr": 10000.0,
            "return_count_90d_trigger": 4,
            "return_ratio_trigger": 0.30,
            "default_return_window_days": 10,
            "min_orders_for_behavioral_baseline": 3,
        },
        "category_rules": [],
    }


def run_full_investigation(
    db: Database,
    *,
    claim_id: str,
    actor_id: str,
    actor_email: str,
    persist: bool = True,
) -> dict[str, Any]:
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise ValueError(f"Return claim '{claim_id}' not found.")

    customer = db["customers"].find_one({"customer_id": claim["customer_id"]})
    order = db["orders"].find_one({"order_id": claim["order_id"]})
    product = db["products"].find_one({"sku": order["sku"]}) if order and order.get("sku") else None
    policy = get_active_policy(db)

    inv_id = f"INV-{uuid4().hex[:8].upper()}"
    started_at = datetime.now(timezone.utc)
    orig_status = str(claim.get("status") or "NEW")
    already_forwarded = bool(claim.get("forwarded_to_supervisor", False)) and orig_status in (
        "AWAITING_DELIVERY_AGENT_FEEDBACK",
        "READY_FOR_SUPERVISOR_REVIEW",
    )

    if persist:
        if not already_forwarded:
            db["return_claims"].update_one(
                {"claim_id": claim_id},
                {
                    "$set": {
                        "status": "INVESTIGATION_IN_PROGRESS",
                        "investigation_status": "in_progress",
                        "updated_at": started_at,
                    }
                },
            )
            record_workflow_status_change(
                db,
                claim_id=claim_id,
                from_status=orig_status,
                to_status="INVESTIGATION_IN_PROGRESS",
                actor={"user_code": actor_id, "email": actor_email},
                reason=f"7-agent investigation {inv_id} initiated.",
                is_synthetic=bool(claim.get("is_synthetic", False)),
            )
            publish_workflow_event(
                "investigation_started",
                claim_id,
                claim_status="INVESTIGATION_IN_PROGRESS",
                assigned_delivery_agent_id=claim.get("assigned_delivery_agent_id"),
            )
        record_audit_event(
            db,
            actor_id=actor_id,
            actor_email=actor_email,
            event_type="INVESTIGATION_STARTED",
            record_ref=claim_id,
            details={"investigation_id": inv_id},
            is_synthetic=bool(claim.get("is_synthetic", False)),
        )

    context: dict[str, Any] = {
        "db": db,
        "investigation_id": inv_id,
        "claim_id": claim_id,
        "claim": claim,
        "customer": customer,
        "order": order,
        "product": product,
        "policy": policy,
        "runtime_config": resolve_runtime_config(db),
        "upstream_outputs": {},
        "all_findings": [],
    }

    agents = [
        ClaimAnalysisAgent(),
        GraphInvestigationAgent(),
        VisualEvidenceAgent(),
        BehavioralAnalysisAgent(),
        RiskIntelligenceAgent(),
        PolicyRecommendationAgent(),
        ExplanationAgent(),
    ]

    execution_records: list[dict[str, Any]] = []
    timeline: list[dict[str, Any]] = [
        {
            "step": 1,
            "event": f"Investigation {inv_id} initiated for {claim_id}",
            "timestamp": started_at.isoformat(),
        }
    ]

    for idx, agent in enumerate(agents, start=2):
        res = agent.run(context)
        res_dict = res.model_dump()
        context["upstream_outputs"][agent.agent_code] = res_dict["outputs"]
        context["all_findings"].extend(res_dict["findings"])
        execution_records.append(res_dict)
        timeline.append({
            "step": idx,
            "event": f"{agent.agent_code} {agent.agent_name} ({res.status} · {res.execution_time_ms}ms)",
            "timestamp": res.executed_at.isoformat(),
        })

    risk_out = context["upstream_outputs"].get("AG-05", {})
    assessment = risk_out.get("assessment", {})
    policy_out = context["upstream_outputs"].get("AG-06", {})
    expl_out = context["upstream_outputs"].get("AG-07", {})

    composite_score = float(assessment.get("composite_score", 0.0))
    risk_category = str(assessment.get("risk_category", "Low"))
    confidence = float(assessment.get("confidence", 0.5))
    completeness = float(assessment.get("data_completeness", 0.0))

    new_status = "INVESTIGATION_COMPLETED"
    completed_at = datetime.now(timezone.utc)

    investigation_doc = {
        "investigation_id": inv_id,
        "claim_id": claim_id,
        "customer_id": claim["customer_id"],
        "order_id": claim["order_id"],
        "initiated_by": actor_id,
        "status": "completed",
        "started_at": started_at,
        "completed_at": completed_at,
        "risk_score": composite_score,
        "risk_category": risk_category,
        "confidence": confidence,
        "data_completeness": completeness,
        "summary": expl_out.get("executive_summary", ""),
        "explanation_source": expl_out.get("explanation_source", "deterministic_fallback"),
        "llm_provider": expl_out.get("llm_provider", "none"),
        "llm_model": expl_out.get("llm_model", ""),
        "llm_error": expl_out.get("llm_error"),
        "structured_explanation": expl_out.get("structured_explanation"),
        "findings": context["all_findings"],
        "policy_evaluation": policy_out,
        "timeline": timeline,
        "agent_execution_ids": [e["execution_id"] for e in execution_records],
        "assessment_id": assessment.get("assessment_id"),
        "is_synthetic": bool(claim.get("is_synthetic", False)),
    }

    if persist:
        db["agent_executions"].insert_many([dict(r) for r in execution_records])
        if assessment:
            db["risk_assessments"].insert_one({
                **assessment,
                "is_synthetic": bool(claim.get("is_synthetic", False)),
            })
        db["investigations"].insert_one(dict(investigation_doc))
        final_inv_status = orig_status if already_forwarded else new_status
        claim_update_fields = {
            "risk_score": composite_score,
            "risk_category": risk_category,
            "confidence": confidence,
            "data_completeness": completeness,
            "latest_investigation_id": inv_id,
            "updated_at": completed_at,
        }
        if not already_forwarded:
            claim_update_fields.update({
                "status": new_status,
                "investigation_status": "completed",
                "forwarded_to_supervisor": False,
                "supervisor_review_status": "pending",
            })
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {"$set": claim_update_fields},
        )
        if not already_forwarded:
            record_workflow_status_change(
                db,
                claim_id=claim_id,
                from_status="INVESTIGATION_IN_PROGRESS",
                to_status=new_status,
                actor={"user_code": actor_id, "email": actor_email},
                reason=f"7-agent investigation {inv_id} completed.",
                is_synthetic=bool(claim.get("is_synthetic", False)),
            )
        publish_workflow_event(
            "investigation_completed",
            claim_id,
            claim_status=final_inv_status,
            assigned_delivery_agent_id=claim.get("assigned_delivery_agent_id"),
        )
        if risk_category in ("High", "Critical"):
            db["notifications"].insert_one({
                "notification_id": f"NTF-{uuid4().hex[:6].upper()}",
                "title": f"{'Escalation' if risk_category == 'Critical' else 'High Risk Alert'} · {claim_id}",
                "message": f"Score {composite_score}/100 ({risk_category}) — {policy_out.get('recommended_action', 'Review required')}",
                "severity": risk_category.lower(),
                "claim_id": claim_id,
                "read": False,
                "created_at": completed_at,
            })

        record_audit_event(
            db,
            actor_id=actor_id,
            actor_email=actor_email,
            event_type="INVESTIGATION_COMPLETED",
            record_ref=claim_id,
            details={
                "investigation_id": inv_id,
                "composite_score": composite_score,
                "risk_category": risk_category,
                "agents_run": len(execution_records),
            },
            is_synthetic=bool(claim.get("is_synthetic", False)),
        )
        record_audit_event(
            db,
            actor_id=actor_id,
            actor_email=actor_email,
            event_type="INVESTIGATION_EXECUTED",
            record_ref=claim_id,
            details={
                "investigation_id": inv_id,
                "composite_score": composite_score,
                "risk_category": risk_category,
                "agents_run": len(execution_records),
            },
            is_synthetic=bool(claim.get("is_synthetic", False)),
        )
        record_audit_event(
            db,
            actor_id=actor_id,
            actor_email=actor_email,
            event_type="RISK_CALCULATED",
            record_ref=assessment.get("assessment_id", claim_id),
            details={
                "claim_id": claim_id,
                "composite_score": composite_score,
                "risk_category": risk_category,
                "completeness": completeness,
            },
            is_synthetic=bool(claim.get("is_synthetic", False)),
        )

    return {
        "investigation": investigation_doc,
        "agent_executions": execution_records,
        "risk_assessment": assessment,
        "policy_evaluation": policy_out,
    }
