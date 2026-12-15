from datetime import datetime, timezone
import random
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import get_current_user
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import ReturnClaimCreate, ReturnClaimUpdate

router = APIRouter(prefix="/claims", tags=["Return Claims"])


@router.get("")
def list_claims(
    search: str | None = Query(default=None),
    risk_category: str | None = Query(default=None),
    claim_status: str | None = Query(default=None, alias="status"),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    query: dict = {}
    if search:
        rx = {"$regex": search.strip(), "$options": "i"}
        query["$or"] = [
            {"claim_id": rx},
            {"customer_id": rx},
            {"order_id": rx},
            {"product_name": rx},
            {"return_reason_category": rx},
        ]
    if risk_category and risk_category.lower() != "all":
        query["risk_category"] = risk_category
    if claim_status and claim_status.lower() != "all":
        query["status"] = claim_status

    allowed_sorts = {"created_at", "risk_score", "refund_amount_inr", "claim_id"}
    sort_field = sort_by if sort_by in allowed_sorts else "created_at"
    direction = DESCENDING if sort_dir.lower() == "desc" else ASCENDING

    total = db["return_claims"].count_documents(query)
    skip = (page - 1) * page_size
    docs = list(
        db["return_claims"]
        .find(query)
        .sort(sort_field, direction)
        .skip(skip)
        .limit(page_size)
    )
    return {
        "items": [serialize_doc(d) for d in docs],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_claim(
    payload: ReturnClaimCreate,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    customer = db["customers"].find_one({"customer_id": payload.customer_id})
    if not customer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    order = db["orders"].find_one({"order_id": payload.order_id})
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    product = db["products"].find_one({"sku": order.get("sku")})

    clm_id = payload.claim_id
    if not clm_id:
        clm_id = f"CLM-{random.randint(2100, 9999)}"
        while db["return_claims"].find_one({"claim_id": clm_id}):
            clm_id = f"CLM-{random.randint(2100, 9999)}"

    now = datetime.now(timezone.utc)
    doc = {
        "claim_id": clm_id,
        "customer_id": payload.customer_id,
        "order_id": payload.order_id,
        "product_sku": order.get("sku"),
        "product_name": (product or {}).get("name", order.get("sku", "Product")),
        "return_reason_category": payload.return_reason_category,
        "return_reason_text": payload.return_reason_text,
        "refund_amount_inr": payload.refund_amount_inr,
        "courier_inbound_weight_grams": payload.courier_inbound_weight_grams,
        "status": "Queued for Agent Scoring",
        "risk_score": None,
        "risk_category": None,
        "confidence": None,
        "data_completeness": None,
        "latest_investigation_id": None,
        "assigned_analyst": payload.assigned_analyst or current_user["email"],
        "created_at": now,
        "updated_at": now,
        "is_synthetic": payload.is_synthetic,
    }
    try:
        res = db["return_claims"].insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Claim '{clm_id}' already exists.")

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="CLAIM_CREATED",
        record_ref=clm_id,
        details={"order_id": payload.order_id, "refund_inr": payload.refund_amount_inr},
        is_synthetic=payload.is_synthetic,
    )
    return serialize_doc(db["return_claims"].find_one({"_id": res.inserted_id}))


@router.get("/{claim_id}")
def get_claim_detail(
    claim_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    customer = db["customers"].find_one({"customer_id": claim["customer_id"]})
    order = db["orders"].find_one({"order_id": claim["order_id"]})
    product = db["products"].find_one({"sku": (order or {}).get("sku")}) if order else None

    cust_orders_count = db["orders"].count_documents({"customer_id": claim["customer_id"]})
    prior_claims = list(
        db["return_claims"]
        .find({"customer_id": claim["customer_id"], "claim_id": {"$ne": claim_id}})
        .sort("created_at", -1)
    )
    lifetime_refunds = sum(float(c.get("refund_amount_inr", 0.0)) for c in prior_claims)
    evidence_items = list(db["evidence"].find({"claim_id": claim_id}).sort("uploaded_at", -1))
    investigation = db["investigations"].find_one({"claim_id": claim_id}, sort=[("completed_at", -1)])
    agent_executions = []
    if investigation:
        agent_executions = list(
            db["agent_executions"].find({"investigation_id": investigation["investigation_id"]})
        )
    risk_assessment = db["risk_assessments"].find_one({"claim_id": claim_id}, sort=[("calculated_at", -1)])
    decisions = list(db["analyst_decisions"].find({"claim_id": claim_id}).sort("decided_at", -1))

    return serialize_doc({
        "claim": claim,
        "customer": customer,
        "customer_stats": {
            "total_orders": cust_orders_count,
            "prior_returns": len(prior_claims),
            "return_rate_pct": round((len(prior_claims) + 1) / max(1, cust_orders_count) * 100.0, 1),
            "lifetime_refunds_inr": round(lifetime_refunds, 2),
        },
        "prior_claims": prior_claims[:5],
        "order": order,
        "product": product,
        "evidence": evidence_items,
        "investigation": investigation,
        "agent_executions": agent_executions,
        "risk_assessment": risk_assessment,
        "decisions": decisions,
    })


@router.patch("/{claim_id}")
def update_claim(
    claim_id: str,
    payload: ReturnClaimUpdate,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if updates:
        updates["updated_at"] = datetime.now(timezone.utc)
        db["return_claims"].update_one({"claim_id": claim_id}, {"$set": updates})
        record_audit_event(
            db,
            actor_id=current_user["user_code"],
            actor_email=current_user["email"],
            event_type="CLAIM_UPDATED",
            record_ref=claim_id,
            details={k: v for k, v in updates.items() if k != "updated_at"},
            is_synthetic=bool(claim.get("is_synthetic", False)),
        )

    return serialize_doc(db["return_claims"].find_one({"claim_id": claim_id}))
