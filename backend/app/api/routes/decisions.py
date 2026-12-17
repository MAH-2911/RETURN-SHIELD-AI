from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, status
from pymongo import DESCENDING
from pymongo.database import Database
from app.api.deps import require_supervisor_only
from app.api.routes.events import publish_workflow_event
from app.audit.logger import record_audit_event
from app.core.workflow import record_workflow_status_change, validate_status_transition
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import AnalystDecisionCreate

router = APIRouter(prefix="/decisions", tags=["Supervisor Decisions"])

LEGACY_DECISION_MAP = {
    "Mark as Legitimate Return": ("ACCEPTED", "accepted", "Legitimate Return"),
    "Confirm Fraud After Review": ("REJECTED", "rejected", "Confirmed Fraud"),
}


@router.get("")
def list_decisions(
    current_user: dict = Depends(require_supervisor_only),
    db: Database = Depends(get_database),
):
    docs = list(db["supervisor_decisions"].find().sort("decided_at", DESCENDING).limit(50))
    pending_claims = list(
        db["return_claims"]
        .find({"status": {"$nin": ["ACCEPTED", "REJECTED"]}})
        .sort([("forwarded_at", DESCENDING), ("risk_score", DESCENDING), ("created_at", DESCENDING)])
    )
    return serialize_doc({
        "pending_claims": pending_claims,
        "decisions": docs,
    })


@router.post("", status_code=status.HTTP_201_CREATED)
def record_supervisor_decision_legacy(
    payload: AnalystDecisionCreate,
    current_user: dict = Depends(require_supervisor_only),
    db: Database = Depends(get_database),
):
    """Restricted strictly to Investigation Supervisor; requires forwarded investigation + Delivery Agent feedback."""
    claim = db["return_claims"].find_one({"claim_id": payload.claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    if claim.get("status") in ("ACCEPTED", "REJECTED"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Claim is already finalized.")
    if not claim.get("forwarded_to_supervisor") or not claim.get("latest_investigation_id"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Investigation must be forwarded by Analyst to Supervisor first.",
        )
    latest_fb = db["delivery_feedback"].find_one({"claim_id": payload.claim_id}, sort=[("submitted_at", DESCENDING)])
    if claim.get("delivery_feedback_status") != "submitted" or not latest_fb:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="AWAITING DELIVERY AGENT FEEDBACK",
        )

    mapped = LEGACY_DECISION_MAP.get(payload.decision)
    if not mapped:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use /api/v1/supervisor/claims/{claim_id}/decision for ACCEPTED/REJECTED or request-investigation.",
        )

    final_status, review_status, default_gt = mapped
    now = datetime.now(timezone.utc)
    dec_id = f"DEC-{uuid4().hex[:8].upper()}"

    doc = {
        "decision_id": dec_id,
        "claim_id": payload.claim_id,
        "supervisor_id": current_user["user_code"],
        "supervisor_name": current_user["full_name"],
        "supervisor_email": current_user["email"],
        "analyst_id": current_user["user_code"],
        "analyst_name": f"{current_user['full_name']} (Supervisor)",
        "analyst_email": current_user["email"],
        "decision": final_status,
        "notes": payload.notes,
        "justification": payload.notes,
        "ground_truth_label": payload.ground_truth_label or default_gt,
        "decided_at": now,
        "is_synthetic": bool(claim.get("is_synthetic", False)),
    }
    db["supervisor_decisions"].insert_one(doc)
    db["analyst_decisions"].insert_one(dict(doc))
    prev_status = str(claim.get("status") or "READY_FOR_SUPERVISOR_REVIEW")
    validate_status_transition(prev_status, final_status)
    db["return_claims"].update_one(
        {"claim_id": payload.claim_id},
        {
            "$set": {
                "status": final_status,
                "supervisor_review_status": review_status,
                "delivery_feedback_locked": True,
                "delivery_feedback_reopened": False,
                "final_decision": final_status,
                "final_decision_by": current_user["user_code"],
                "final_decision_at": now,
                "final_decision_justification": payload.notes,
                "updated_at": now,
            }
        },
    )

    record_workflow_status_change(
        db,
        claim_id=payload.claim_id,
        from_status=prev_status,
        to_status=final_status,
        actor=current_user,
        reason=f"Supervisor final decision: {final_status}.",
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="SUPERVISOR_CLAIM_ACCEPTED" if final_status == "ACCEPTED" else "SUPERVISOR_CLAIM_REJECTED",
        record_ref=payload.claim_id,
        details={"decision_id": dec_id, "decision": final_status, "justification": payload.notes},
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    publish_workflow_event(
        "supervisor_decision",
        payload.claim_id,
        claim_status=final_status,
        assigned_delivery_agent_id=claim.get("assigned_delivery_agent_id"),
    )
    return serialize_doc(doc)
