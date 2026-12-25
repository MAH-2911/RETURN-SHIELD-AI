from datetime import datetime, timezone
import random
from typing import Any, Callable
from uuid import uuid4
from fastapi import HTTPException, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.routes.events import publish_workflow_event
from app.audit.logger import record_audit_event
from app.core.claim_identity import compute_canonical_claim_fingerprint, compute_content_fingerprint
from app.core.workflow import record_assignment_history, select_random_eligible_delivery_agent
from app.database.mongodb import serialize_doc


def generate_unique_claim_id(db: Database, requested_claim_id: str | None = None) -> str:
    """Generate a collision-free CLM-XXXX identifier matching the existing claim ID pattern."""
    if requested_claim_id:
        return requested_claim_id
    for _ in range(40):
        candidate = f"CLM-{random.randint(2100, 9999)}"
        if not db["return_claims"].find_one({"claim_id": candidate}, {"_id": 1}):
            return candidate
    for _ in range(40):
        candidate = f"CLM-{random.randint(10000, 99999)}"
        if not db["return_claims"].find_one({"claim_id": candidate}, {"_id": 1}):
            return candidate
    return f"CLM-{uuid4().hex[:6].upper()}"


def create_and_assign_claim_record(
    db: Database,
    *,
    customer_id: str,
    order_id: str,
    product_sku: str | None = None,
    return_reason_category: str,
    return_reason_text: str,
    refund_amount_inr: float,
    courier_inbound_weight_grams: float | None,
    return_request_date: Any = None,
    external_request_id: str | None = None,
    explicit_order_id_provided: bool = True,
    assigned_analyst: str | None,
    actor: dict[str, Any],
    claim_id: str | None = None,
    is_synthetic: bool = False,
    creation_source: str = "manual",
    import_id: str | None = None,
    selected_agent_override: dict[str, Any] | None = None,
    eligible_agents_pool: list[dict[str, Any]] | None = None,
    defer_email_dispatch: bool = False,
    schedule_background_email: Callable[[str, dict[str, Any]], None] | None = None,
    emit_sse: bool = True,
) -> dict[str, Any]:
    """
    Canonical claim creation + duplicate protection + automatic eligible Delivery Agent assignment
    shared by both individual POST /claims and Excel Bulk Import.
    """
    customer = db["customers"].find_one({"customer_id": customer_id})
    if not customer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    order = db["orders"].find_one({"order_id": order_id})
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    resolved_sku = str(product_sku or order.get("sku") or "").strip().upper()
    product = db["products"].find_one({"sku": resolved_sku}) if resolved_sku else None

    fp = compute_canonical_claim_fingerprint(
        customer_id=customer_id,
        order_id=order_id,
        product_sku=resolved_sku,
        return_reason_category=return_reason_category,
        return_reason_text=return_reason_text,
        refund_amount_inr=refund_amount_inr,
        return_request_date=return_request_date,
        external_request_id=external_request_id,
    )
    cfp = compute_content_fingerprint(
        customer_id=customer_id,
        product_sku=resolved_sku,
        return_reason_category=return_reason_category,
        return_reason_text=return_reason_text,
        refund_amount_inr=refund_amount_inr,
        return_request_date=return_request_date,
        external_request_id=external_request_id,
    )

    existing_dup = db["return_claims"].find_one({"claim_fingerprint": fp}, {"claim_id": 1})
    if existing_dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate claim detected: matching claim '{existing_dup['claim_id']}' already exists.",
        )
    if not explicit_order_id_provided:
        existing_auto_dup = db["return_claims"].find_one(
            {"content_fingerprint": cfp, "order_id_auto_generated": True},
            {"claim_id": 1},
        )
        if existing_auto_dup:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate claim detected: matching claim '{existing_auto_dup['claim_id']}' already exists.",
            )

    clm_id = generate_unique_claim_id(db, claim_id)
    now = datetime.now(timezone.utc)

    if selected_agent_override is not None:
        selected_agent = db["users"].find_one({"user_code": selected_agent_override["user_code"]})
    elif eligible_agents_pool is not None:
        import secrets
        picked = secrets.choice(eligible_agents_pool) if eligible_agents_pool else None
        selected_agent = db["users"].find_one({"user_code": picked["user_code"]}) if picked else None
    else:
        selected_agent = select_random_eligible_delivery_agent(db)

    assigned_dlv_id = selected_agent["user_code"] if selected_agent else None
    initial_status = "DELIVERY_AGENT_ASSIGNED" if selected_agent else "NEW"

    doc: dict[str, Any] = {
        "claim_id": clm_id,
        "customer_id": customer_id,
        "order_id": order_id,
        "product_sku": resolved_sku,
        "product_name": (product or {}).get("name", resolved_sku or "Product"),
        "return_reason_category": return_reason_category,
        "return_reason_text": return_reason_text,
        "refund_amount_inr": refund_amount_inr,
        "courier_inbound_weight_grams": courier_inbound_weight_grams,
        "return_request_date": return_request_date,
        "external_request_id": (external_request_id or "").strip() or None,
        "claim_fingerprint": fp,
        "content_fingerprint": cfp,
        "fingerprint_enforced": True,
        "historical_duplicate_conflict": False,
        "order_id_auto_generated": not explicit_order_id_provided,
        "status": initial_status,
        "risk_score": None,
        "risk_category": None,
        "confidence": None,
        "data_completeness": None,
        "latest_investigation_id": None,
        "investigation_status": "pending",
        "forwarded_to_supervisor": False,
        "forwarded_at": None,
        "forwarded_by": None,
        "supervisor_review_status": "pending",
        "delivery_feedback_status": "pending" if selected_agent else "not_assigned",
        "delivery_feedback_locked": False,
        "delivery_feedback_reopened": False,
        "assigned_analyst": assigned_analyst or actor["email"],
        "assigned_delivery_agent_id": assigned_dlv_id,
        "assignment_status": "assigned" if selected_agent else "delivery_assignment_pending",
        "assignment_method": "automatic_random" if selected_agent else None,
        "assigned_at": now if selected_agent else None,
        "assignment_epoch": 1 if selected_agent else 0,
        "assignment_email_status": "pending" if selected_agent else "recipient_not_assigned",
        "assignment_delivery_state": "QUEUED" if selected_agent else "FAILED",
        "report_email_status": "pending" if selected_agent else "recipient_not_assigned",
        "report_delivery_state": "QUEUED" if selected_agent else "FAILED",
        "investigation_notes": [],
        "workflow_history": [
            {
                "history_id": f"WFL-{uuid4().hex[:8].upper()}",
                "from_status": "NEW",
                "to_status": initial_status,
                "actor_id": actor["user_code"],
                "actor_email": actor["email"],
                "reason": (
                    f"Return claim created ({creation_source})."
                    + (
                        " Random eligible Delivery Agent assigned."
                        if selected_agent
                        else " No eligible Delivery Agent available."
                    )
                ),
                "changed_at": now.isoformat(),
            }
        ],
        "creation_source": creation_source,
        "created_at": now,
        "updated_at": now,
        "is_synthetic": is_synthetic,
    }
    if import_id:
        doc["import_id"] = import_id

    try:
        res = db["return_claims"].insert_one(doc)
    except DuplicateKeyError:
        existing_race = db["return_claims"].find_one({"claim_fingerprint": fp}, {"claim_id": 1})
        if existing_race:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate claim detected (concurrent request blocked). Existing Claim ID: '{existing_race['claim_id']}'.",
            )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Claim '{clm_id}' already exists.")

    audit_details: dict[str, Any] = {"order_id": order_id, "refund_inr": refund_amount_inr, "creation_source": creation_source}
    if import_id:
        audit_details["import_id"] = import_id

    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="CLAIM_CREATED",
        record_ref=clm_id,
        details=audit_details,
        is_synthetic=is_synthetic,
    )

    if selected_agent:
        record_assignment_history(
            db,
            claim_id=clm_id,
            previous_agent_id=None,
            new_agent_id=assigned_dlv_id,
            method="automatic_random",
            assigned_by_id=actor["user_code"],
            assigned_by_email=actor["email"],
            reason=f"Automatic random eligible Delivery Agent assignment on claim creation ({creation_source}).",
            status_result="assigned",
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="DELIVERY_AGENT_AUTO_ASSIGNED",
            record_ref=clm_id,
            details={
                "assigned_delivery_agent_id": assigned_dlv_id,
                "assignment_method": "automatic_random",
                **({"import_id": import_id} if import_id else {}),
            },
            is_synthetic=is_synthetic,
        )
        if schedule_background_email and not defer_email_dispatch:
            actor_snap = {"user_code": actor["user_code"], "email": actor["email"]}
            schedule_background_email(clm_id, actor_snap)
    else:
        record_assignment_history(
            db,
            claim_id=clm_id,
            previous_agent_id=None,
            new_agent_id=None,
            method="automatic_random",
            assigned_by_id=actor["user_code"],
            assigned_by_email=actor["email"],
            reason="No eligible active verified Delivery Agent account available in MongoDB.",
            status_result="delivery_assignment_pending",
        )
        db["notifications"].insert_one({
            "notification_id": f"NTF-{uuid4().hex[:6].upper()}",
            "title": f"Delivery Assignment Pending · {clm_id}",
            "message": "No active, verified, allowed Delivery Agent exists. Admin action required.",
            "severity": "high",
            "claim_id": clm_id,
            "read": False,
            "created_at": now,
        })
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="DELIVERY_AGENT_ASSIGNMENT_FAILED",
            record_ref=clm_id,
            details={"reason": "no_eligible_delivery_agent", "assignment_status": "delivery_assignment_pending"},
            is_synthetic=is_synthetic,
        )

    if emit_sse:
        publish_workflow_event(
            "claim_created",
            clm_id,
            claim_status=initial_status,
            assigned_delivery_agent_id=assigned_dlv_id,
            extra={"import_id": import_id} if import_id else None,
        )

    created = serialize_doc(db["return_claims"].find_one({"_id": res.inserted_id})) or {}
    if selected_agent:
        created["delivery_agent_name"] = selected_agent["full_name"]
    else:
        created["assignment_warning"] = "No eligible Delivery Agent available; claim marked delivery_assignment_pending."
    return created
