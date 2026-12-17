from datetime import datetime, timezone
import re
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import require_investigator_or_admin
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import CustomerCreate, CustomerUpdate

router = APIRouter(prefix="/customers", tags=["Customers"])


@router.get("")
def list_customers(
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    query: dict = {}
    if search:
        rx = {"$regex": re.escape(search.strip()), "$options": "i"}
        query["$or"] = [{"customer_id": rx}, {"full_name": rx}, {"email": rx}, {"city": rx}]
    docs = list(db["customers"].find(query).sort("created_at", -1).limit(limit))
    return {"items": [serialize_doc(d) for d in docs], "total": db["customers"].count_documents(query)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    current_user: dict = Depends(require_investigator_or_admin),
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
    current_user: dict = Depends(require_investigator_or_admin),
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


@router.patch("/{customer_id}")
def update_customer(
    customer_id: str,
    payload: CustomerUpdate,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    cust = db["customers"].find_one({"customer_id": customer_id})
    if not cust:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if updates:
        updates["updated_at"] = datetime.now(timezone.utc)
        db["customers"].update_one({"customer_id": customer_id}, {"$set": updates})
        audit_details = {k: v for k, v in updates.items() if k != "updated_at"}
        record_audit_event(
            db,
            actor_id=current_user["user_code"],
            actor_email=current_user["email"],
            event_type="CUSTOMER_UPDATED",
            record_ref=customer_id,
            details=audit_details,
            is_synthetic=bool(cust.get("is_synthetic", False)),
        )
    return serialize_doc(db["customers"].find_one({"customer_id": customer_id}))


@router.delete("/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_customer(
    customer_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    cust = db["customers"].find_one({"customer_id": customer_id})
    if not cust:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    if db["orders"].count_documents({"customer_id": customer_id}) > 0 or db["return_claims"].count_documents({"customer_id": customer_id}) > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete customer with existing orders or return claims.",
        )
    db["customers"].delete_one({"customer_id": customer_id})
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="CUSTOMER_DELETED",
        record_ref=customer_id,
        details={"email": cust.get("email", "")},
        is_synthetic=bool(cust.get("is_synthetic", False)),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
