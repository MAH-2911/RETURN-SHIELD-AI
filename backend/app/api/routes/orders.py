from datetime import datetime, timedelta, timezone
import random
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import get_current_user
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import OrderCreate

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.get("")
def list_orders(
    customer_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    query: dict = {}
    if customer_id:
        query["customer_id"] = customer_id
    docs = list(db["orders"].find(query).sort("ordered_at", -1).limit(limit))
    return {"items": [serialize_doc(d) for d in docs], "total": db["orders"].count_documents(query)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreate,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    if not db["customers"].find_one({"customer_id": payload.customer_id}):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    if not db["products"].find_one({"sku": payload.sku}):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product SKU not found.")

    oid = payload.order_id
    if not oid:
        oid = f"ORD-{random.randint(9200, 9999)}"
        while db["orders"].find_one({"order_id": oid}):
            oid = f"ORD-{random.randint(9200, 9999)}"

    now = datetime.now(timezone.utc)
    delivered_at = payload.delivered_at or (now - timedelta(days=2))
    doc = {
        **payload.model_dump(),
        "order_id": oid,
        "ordered_at": delivered_at - timedelta(days=3),
        "delivered_at": delivered_at,
    }
    try:
        res = db["orders"].insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Order '{oid}' already exists.")

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="ORDER_CREATED",
        record_ref=oid,
        details={"customer_id": payload.customer_id, "sku": payload.sku, "value_inr": payload.order_value_inr},
        is_synthetic=payload.is_synthetic,
    )
    return serialize_doc(db["orders"].find_one({"_id": res.inserted_id}))
