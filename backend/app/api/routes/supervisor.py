from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, status
from pymongo import DESCENDING
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import require_supervisor_only
from app.api.routes.events import publish_workflow_event
from app.audit.logger import record_audit_event
from app.core.workflow import record_workflow_status_change, validate_status_transition
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import SupervisorDecisionRequest, SupervisorRequestClarification
from app.services.email_service import get_email_delivery_summary
from app.services.report_service import build_investigation_report

router = APIRouter(prefix="/supervisor", tags=["Supervisor Review & Approval"])


def _evaluate_decision_gate(db: Database, claim: dict) -> tuple[bool, str | None, dict | None]:
    status_val = str(claim.get("status") or "NEW")
    if status_val in ("ACCEPTED", "REJECTED"):
        return False, f"Claim is already finalized as {status_val}.", None

    if not claim.get("forwarded_to_supervisor") or not claim.get("latest_investigation_id"):
        return False, "Investigation must be completed by Analyst and forwarded to Supervisor first.", None

    latest_fb = db["delivery_feedback"].find_one(
        {"claim_id": claim["claim_id"], "is_active": True},
        sort=[("submitted_at", DESCENDING)],
    )
    if not latest_fb:
        latest_fb = db["delivery_feedback"].find_one(
            {"claim_id": claim["claim_id"]},
            sort=[("submitted_at", DESCENDING)],
        )
    if (
        claim.get("delivery_feedback_status") != "submitted"
        or bool(claim.get("delivery_feedback_reopened", False))
        or not latest_fb
    ):
        return False, "AWAITING DELIVERY AGENT FEEDBACK", latest_fb

    return True, None, latest_fb


@router.get("/reviews")
def list_supervisor_reviews(
    current_user: dict = Depends(require_supervisor_only),
    db: Database = Depends(get_database),
):
    all_claims = list(
        db["return_claims"]
        .find()
        .sort([("forwarded_at", DESCENDING), ("risk_score", DESCENDING), ("created_at", DESCENDING)])
    )
    dlv_map = {
        u["user_code"]: u
        for u in db["users"].find({"role": "Delivery Agent"}, {"password_hash": 0, "token_version": 0})
    }
    fb_claims = {
        doc["claim_id"]
        for doc in db["delivery_feedback"].find({}, {"claim_id": 1})
    }

    enriched = []
    for c in all_claims:
        s = serialize_doc(c) or {}
        dlv = dlv_map.get(c.get("assigned_delivery_agent_id", ""))
        s["delivery_agent_name"] = dlv.get("full_name") if dlv else None
        s["delivery_agent_email"] = dlv.get("email") if dlv else None
        s["has_delivery_feedback"] = c["claim_id"] in fb_claims and c.get("delivery_feedback_status") == "submitted"
        can_decide, block_reason, _ = _evaluate_decision_gate(db, c)
        s["can_finalize_decision"] = can_decide
        s["blocking_reason"] = block_reason
        enriched.append(s)

    decisions = list(db["supervisor_decisions"].find().sort("decided_at", DESCENDING).limit(50))
    return serialize_doc({
        "ready_for_review": [c for c in enriched if c.get("can_finalize_decision")],
        "awaiting_feedback": [
            c for c in enriched
            if c.get("forwarded_to_supervisor")
            and not c.get("has_delivery_feedback")
            and c.get("status") not in ("ACCEPTED", "REJECTED", "ADDITIONAL_INVESTIGATION_REQUIRED")
        ],
        "additional_investigation_required": [
            c for c in enriched if c.get("status") == "ADDITIONAL_INVESTIGATION_REQUIRED"
        ],
        "decided": [c for c in enriched if c.get("status") in ("ACCEPTED", "REJECTED")],
        "all_claims": enriched,
        "decisions": decisions,
    })


@router.get("/claims/{claim_id}")
def get_supervisor_claim_review_dossier(
    claim_id: str,
    current_user: dict = Depends(require_supervisor_only),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return claim not found.")

    customer = db["customers"].find_one({"customer_id": claim["customer_id"]})
    order = db["orders"].find_one({"order_id": claim["order_id"]})
    product = db["products"].find_one({"sku": (order or {}).get("sku")}) if order else None
    investigation = db["investigations"].find_one({"claim_id": claim_id}, sort=[("completed_at", DESCENDING)])
    all_investigations = list(db["investigations"].find({"claim_id": claim_id}).sort("completed_at", DESCENDING))
    agent_executions = (
        list(db["agent_executions"].find({"investigation_id": investigation["investigation_id"]}))
        if investigation
        else []
    )
    risk_assessment = db["risk_assessments"].find_one({"claim_id": claim_id}, sort=[("calculated_at", DESCENDING)])
    evidence = list(db["evidence"].find({"claim_id": claim_id}).sort("uploaded_at", DESCENDING))

    dlv_id = claim.get("assigned_delivery_agent_id")
    delivery_agent = (
        db["users"].find_one({"user_code": dlv_id}, {"password_hash": 0, "token_version": 0})
        if dlv_id
        else None
    )
    assignment_history = list(db["assignment_history"].find({"claim_id": claim_id}).sort("assigned_at", DESCENDING))
    delivery_feedback = list(
        db["delivery_feedback"].find({"claim_id": claim_id}).sort([("is_active", DESCENDING), ("version", DESCENDING), ("submitted_at", DESCENDING)])
    )
    active_fb = next((f for f in delivery_feedback if f.get("is_active") is True), None) or (delivery_feedback[0] if delivery_feedback else None)
    supervisor_decisions = list(db["supervisor_decisions"].find({"claim_id": claim_id}).sort("decided_at", DESCENDING))
    audit_trail = list(db["audit_logs"].find({"record_ref": claim_id}).sort("sequence", DESCENDING).limit(25))
    latest_report = db["reports"].find_one({"claim_id": claim_id}, sort=[("generated_at", DESCENDING)])
    report_obj = build_investigation_report(db, claim_id)
    email_delivery = get_email_delivery_summary(db, claim_id=claim_id, report=report_obj, include_recipient_email=True)

    can_decide, block_reason, _ = _evaluate_decision_gate(db, claim)

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="SUPERVISOR_REVIEW_OPENED",
        record_ref=claim_id,
        details={"claim_status": claim.get("status"), "can_finalize_decision": can_decide},
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )

    return serialize_doc({
        "claim": claim,
        "customer": customer,
        "order": order,
        "product": product,
        "investigation": investigation,
        "investigation_history_count": len(all_investigations),
        "agent_executions": agent_executions,
        "risk_assessment": risk_assessment,
        "evidence": evidence,
        "delivery_agent": delivery_agent,
        "assignment_history": assignment_history,
        "delivery_feedback": delivery_feedback,
        "latest_delivery_feedback": active_fb,
        "latest_report": latest_report,
        "email_delivery": email_delivery,
        "supervisor_decisions": supervisor_decisions,
        "audit_trail": audit_trail,
        "can_finalize_decision": can_decide,
        "blocking_reason": block_reason,
    })


@router.post("/claims/{claim_id}/request-investigation")
def request_further_investigation(
    claim_id: str,
    payload: SupervisorRequestClarification,
    current_user: dict = Depends(require_supervisor_only),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return claim not found.")
    if claim.get("status") in ("ACCEPTED", "REJECTED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot request further investigation on finalized claim ({claim.get('status')}).",
        )

    prev_status = str(claim.get("status") or "AWAITING_DELIVERY_AGENT_FEEDBACK")
    validate_status_transition(prev_status, "ADDITIONAL_INVESTIGATION_REQUIRED")
    now = datetime.now(timezone.utc)
    rec_id = f"DEC-{uuid4().hex[:8].upper()}"
    entry = {
        "decision_id": rec_id,
        "claim_id": claim_id,
        "supervisor_id": current_user["user_code"],
        "supervisor_name": current_user["full_name"],
        "supervisor_email": current_user["email"],
        "action": "ADDITIONAL_INVESTIGATION_REQUIRED",
        "decision": "Further Investigation Requested",
        "justification": payload.reason,
        "ground_truth_label": "Pending",
        "decided_at": now,
        "is_synthetic": bool(claim.get("is_synthetic", False)),
    }
    db["supervisor_decisions"].insert_one(entry)

    db["return_claims"].update_one(
        {"claim_id": claim_id},
        {
            "$set": {
                "status": "ADDITIONAL_INVESTIGATION_REQUIRED",
                "investigation_status": "additional_required",
                "forwarded_to_supervisor": False,
                "supervisor_review_status": "additional_investigation_required",
                "supervisor_feedback_to_analyst": payload.reason,
                "updated_at": now,
            }
        },
    )

    try:
        db["notifications"].insert_one({
            "notification_id": f"NTF-{uuid4().hex[:6].upper()}",
            "idempotency_key": f"req_inv:{claim_id}:{rec_id}",
            "title": f"Further Investigation Required · {claim_id}",
            "message": payload.reason,
            "severity": "high",
            "claim_id": claim_id,
            "read": False,
            "created_at": now,
        })
    except DuplicateKeyError:
        pass

    record_workflow_status_change(
        db,
        claim_id=claim_id,
        from_status=prev_status,
        to_status="ADDITIONAL_INVESTIGATION_REQUIRED",
        actor=current_user,
        reason=f"Supervisor requested further Analyst investigation: {payload.reason}",
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="FURTHER_INVESTIGATION_REQUESTED",
        record_ref=claim_id,
        details={"decision_id": rec_id, "reason": payload.reason},
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    publish_workflow_event(
        "investigation_requested",
        claim_id,
        claim_status="ADDITIONAL_INVESTIGATION_REQUIRED",
        assigned_delivery_agent_id=claim.get("assigned_delivery_agent_id"),
    )
    return serialize_doc({"decision": entry, "status": "ADDITIONAL_INVESTIGATION_REQUIRED"})


@router.post("/claims/{claim_id}/request-delivery-info")
def request_additional_delivery_info(
    claim_id: str,
    payload: SupervisorRequestClarification,
    current_user: dict = Depends(require_supervisor_only),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return claim not found.")
    if claim.get("status") in ("ACCEPTED", "REJECTED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot request delivery info on finalized claim ({claim.get('status')}).",
        )
    if not claim.get("assigned_delivery_agent_id"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No delivery agent assigned to this claim.",
        )

    prev_status = str(claim.get("status") or "READY_FOR_SUPERVISOR_REVIEW")
    validate_status_transition(prev_status, "AWAITING_DELIVERY_AGENT_FEEDBACK")
    now = datetime.now(timezone.utc)
    rec_id = f"DEC-{uuid4().hex[:8].upper()}"
    entry = {
        "decision_id": rec_id,
        "claim_id": claim_id,
        "supervisor_id": current_user["user_code"],
        "supervisor_name": current_user["full_name"],
        "supervisor_email": current_user["email"],
        "action": "DELIVERY_INFO_REQUESTED",
        "decision": "Additional Delivery Info Requested",
        "justification": payload.reason,
        "ground_truth_label": "Pending",
        "decided_at": now,
        "is_synthetic": bool(claim.get("is_synthetic", False)),
    }
    db["supervisor_decisions"].insert_one(entry)

    db["return_claims"].update_one(
        {"claim_id": claim_id},
        {
            "$set": {
                "status": "AWAITING_DELIVERY_AGENT_FEEDBACK",
                "delivery_feedback_status": "additional_info_requested",
                "delivery_feedback_locked": False,
                "delivery_feedback_reopened": True,
                "delivery_feedback_requested_note": payload.reason,
                "delivery_feedback_reopened_at": now,
                "delivery_feedback_reopened_by": current_user["user_code"],
                "supervisor_review_status": "awaiting_feedback",
                "updated_at": now,
            }
        },
    )

    try:
        db["notifications"].insert_one({
            "notification_id": f"NTF-{uuid4().hex[:6].upper()}",
            "idempotency_key": f"reopen_dlv:{claim_id}:{rec_id}",
            "title": f"Delivery Clarification Requested · {claim_id}",
            "message": payload.reason,
            "severity": "medium",
            "claim_id": claim_id,
            "read": False,
            "created_at": now,
        })
    except DuplicateKeyError:
        pass

    record_workflow_status_change(
        db,
        claim_id=claim_id,
        from_status=prev_status,
        to_status="AWAITING_DELIVERY_AGENT_FEEDBACK",
        actor=current_user,
        reason=f"Supervisor reopened Delivery Agent feedback: {payload.reason}",
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="DELIVERY_FEEDBACK_REOPENED",
        record_ref=claim_id,
        details={
            "decision_id": rec_id,
            "delivery_agent_id": claim.get("assigned_delivery_agent_id"),
            "reason": payload.reason,
        },
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    publish_workflow_event(
        "delivery_feedback_reopened",
        claim_id,
        claim_status="AWAITING_DELIVERY_AGENT_FEEDBACK",
        assigned_delivery_agent_id=claim.get("assigned_delivery_agent_id"),
    )
    return serialize_doc({"decision": entry, "status": "AWAITING_DELIVERY_AGENT_FEEDBACK"})


@router.post("/claims/{claim_id}/decision", status_code=status.HTTP_201_CREATED)
def record_supervisor_final_decision(
    claim_id: str,
    payload: SupervisorDecisionRequest,
    current_user: dict = Depends(require_supervisor_only),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return claim not found.")

    can_decide, block_reason, latest_fb = _evaluate_decision_gate(db, claim)
    if not can_decide:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=block_reason or "Claim is not eligible for final Supervisor decision.",
        )

    now = datetime.now(timezone.utc)
    dec_id = f"DEC-{uuid4().hex[:8].upper()}"
    is_accepted = payload.decision == "ACCEPTED"
    default_gt = "Legitimate Return" if is_accepted else "Confirmed Fraud"

    decision_doc = {
        "decision_id": dec_id,
        "claim_id": claim_id,
        "supervisor_id": current_user["user_code"],
        "supervisor_name": current_user["full_name"],
        "supervisor_email": current_user["email"],
        # Keep analyst_* aliases for backward report display compatibility
        "analyst_id": current_user["user_code"],
        "analyst_name": f"{current_user['full_name']} (Supervisor)",
        "analyst_email": current_user["email"],
        "action": payload.decision,
        "decision": payload.decision,
        "notes": payload.justification,
        "justification": payload.justification,
        "investigation_id": claim.get("latest_investigation_id"),
        "delivery_feedback_id": (latest_fb or {}).get("feedback_id"),
        "ground_truth_label": payload.ground_truth_label or default_gt,
        "decided_at": now,
        "is_synthetic": bool(claim.get("is_synthetic", False)),
    }
    db["supervisor_decisions"].insert_one(decision_doc)
    db["analyst_decisions"].insert_one(dict(decision_doc))

    prev_status = str(claim.get("status") or "READY_FOR_SUPERVISOR_REVIEW")
    validate_status_transition(prev_status, payload.decision)
    db["return_claims"].update_one(
        {"claim_id": claim_id},
        {
            "$set": {
                "status": payload.decision,
                "supervisor_review_status": "accepted" if is_accepted else "rejected",
                "delivery_feedback_locked": True,
                "delivery_feedback_reopened": False,
                "final_decision": payload.decision,
                "final_decision_by": current_user["user_code"],
                "final_decision_by_name": current_user["full_name"],
                "final_decision_at": now,
                "final_decision_justification": payload.justification,
                "updated_at": now,
            }
        },
    )

    record_workflow_status_change(
        db,
        claim_id=claim_id,
        from_status=prev_status,
        to_status=payload.decision,
        actor=current_user,
        reason=f"Supervisor final decision: {payload.decision}.",
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="SUPERVISOR_CLAIM_ACCEPTED" if is_accepted else "SUPERVISOR_CLAIM_REJECTED",
        record_ref=claim_id,
        details={
            "decision_id": dec_id,
            "decision": payload.decision,
            "investigation_id": claim.get("latest_investigation_id"),
            "delivery_feedback_id": (latest_fb or {}).get("feedback_id"),
            "justification": payload.justification,
        },
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    publish_workflow_event(
        "supervisor_decision",
        claim_id,
        claim_status=payload.decision,
        assigned_delivery_agent_id=claim.get("assigned_delivery_agent_id"),
        extra={"decision_id": dec_id, "decision": payload.decision},
    )
    return serialize_doc(decision_doc)
