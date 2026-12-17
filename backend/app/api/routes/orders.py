from datetime import datetime, timedelta, timezone
import random
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import require_investigator_or_admin
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import OrderCreate, OrderUpdate

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.get("")
def list_orders(
    customer_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: dict = Depends(require_investigator_or_admin),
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
    current_user: dict = Depends(require_investigator_or_admin),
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


@router.patch("/{order_id}")
def update_order(
    order_id: str,
    payload: OrderUpdate,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    order = db["orders"].find_one({"order_id": order_id})
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if updates:
        if "delivered_at" in updates and isinstance(updates["delivered_at"], datetime):
            updates["updated_at"] = datetime.now(timezone.utc)
        db["orders"].update_one({"order_id": order_id}, {"$set": updates})
        audit_details = {
            k: (v.isoformat() if isinstance(v, datetime) else v)
            for k, v in updates.items()
            if k != "updated_at"
        }
        record_audit_event(
            db,
            actor_id=current_user["user_code"],
            actor_email=current_user["email"],
            event_type="ORDER_UPDATED",
            record_ref=order_id,
            details=audit_details,
            is_synthetic=bool(order.get("is_synthetic", False)),
        )
    return serialize_doc(db["orders"].find_one({"order_id": order_id}))


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_order(
    order_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    order = db["orders"].find_one({"order_id": order_id})
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if db["return_claims"].count_documents({"order_id": order_id}) > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete order linked to existing return claims.",
        )
    db["orders"].delete_one({"order_id": order_id})
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="ORDER_DELETED",
        record_ref=order_id,
        details={"customer_id": order.get("customer_id", "")},
        is_synthetic=bool(order.get("is_synthetic", False)),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
