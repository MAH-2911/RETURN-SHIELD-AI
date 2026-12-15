from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import get_current_user
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import CustomerCreate

router = APIRouter(prefix="/customers", tags=["Customers"])


@router.get("")
def list_customers(
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    query: dict = {}
    if search:
        rx = {"$regex": search.strip(), "$options": "i"}
        query["$or"] = [{"customer_id": rx}, {"full_name": rx}, {"email": rx}, {"city": rx}]
    docs = list(db["customers"].find(query).sort("created_at", -1).limit(limit))
    return {"items": [serialize_doc(d) for d in docs], "total": db["customers"].count_documents(query)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    cid = payload.customer_id or f"CUST-{uuid4().hex[:5].upper()}"
    # Ensure pattern-compatible numeric suffix if auto-generated
    if not payload.customer_id:
        import random
        cid = f"CUST-{random.randint(3000, 9999)}"
        while db["customers"].find_one({"customer_id": cid}):
            cid = f"CUST-{random.randint(3000, 9999)}"

    doc = {
        **payload.model_dump(),
        "customer_id": cid,
        "email": payload.email.lower(),
        "created_at": datetime.now(timezone.utc),
    }
    try:
        res = db["customers"].insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Customer '{cid}' already exists.")

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="CUSTOMER_CREATED",
        record_ref=cid,
        details={"city": payload.city, "is_synthetic": payload.is_synthetic},
        is_synthetic=payload.is_synthetic,
    )
    created = db["customers"].find_one({"_id": res.inserted_id})
    return serialize_doc(created)


@router.get("/{customer_id}")
def get_customer(
    customer_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    cust = db["customers"].find_one({"customer_id": customer_id})
    if not cust:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    orders = list(db["orders"].find({"customer_id": customer_id}).sort("ordered_at", -1))
    claims = list(db["return_claims"].find({"customer_id": customer_id}).sort("created_at", -1))
    return serialize_doc({
        "customer": cust,
        "orders": orders,
        "claims": claims,
    })
