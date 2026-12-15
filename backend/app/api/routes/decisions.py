from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database
from app.api.deps import get_current_user
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import AnalystDecisionCreate

router = APIRouter(prefix="/decisions", tags=["Analyst Review & Decisions"])

DECISION_TO_CLAIM_STATUS = {
    "Request Additional Evidence": "Awaiting Evidence",
    "Mark for Further Investigation": "In Investigation",
    "Escalate to Supervisor": "Escalated to Supervisor",
    "Mark as Legitimate Return": "Approved Legitimate",
    "Mark Inconclusive": "Closed Inconclusive",
    "Confirm Fraud After Review": "Confirmed Fraud",
}


@router.get("")
def list_decisions(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    docs = list(db["analyst_decisions"].find().sort("decided_at", -1).limit(50))
    pending_claims = list(
        db["return_claims"]
        .find({
            "status": {
                "$in": [
                    "Pending Analyst Review",
                    "Escalated to Supervisor",
                    "Awaiting Evidence",
                    "In Investigation",
                    "Queued for Agent Scoring",
                ]
            }
        })
        .sort([("risk_score", -1), ("created_at", -1)])
    )
    return serialize_doc({
        "pending_claims": pending_claims,
        "decisions": docs,
    })


@router.post("", status_code=status.HTTP_201_CREATED)
def record_analyst_decision(
    payload: AnalystDecisionCreate,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": payload.claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    now = datetime.now(timezone.utc)
    dec_id = f"DEC-{uuid4().hex[:8].upper()}"
    new_status = DECISION_TO_CLAIM_STATUS[payload.decision]

    doc = {
        "decision_id": dec_id,
        "claim_id": payload.claim_id,
        "analyst_id": current_user["user_code"],
        "analyst_name": current_user["full_name"],
        "analyst_email": current_user["email"],
        "decision": payload.decision,
        "notes": payload.notes,
        "ground_truth_label": payload.ground_truth_label or "Pending",
        "decided_at": now,
        "is_synthetic": bool(claim.get("is_synthetic", False)),
    }
    db["analyst_decisions"].insert_one(doc)
    db["return_claims"].update_one(
        {"claim_id": payload.claim_id},
        {"$set": {"status": new_status, "assigned_analyst": current_user["email"], "updated_at": now}},
    )

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="ANALYST_DECISION_RECORDED",
        record_ref=payload.claim_id,
        details={
            "decision_id": dec_id,
            "decision": payload.decision,
            "new_status": new_status,
            "ground_truth_label": doc["ground_truth_label"],
        },
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )

    return serialize_doc(doc)
