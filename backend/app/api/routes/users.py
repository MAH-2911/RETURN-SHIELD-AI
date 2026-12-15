from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import require_admin
from app.audit.logger import record_audit_event
from app.core.security import hash_password
from app.database.mongodb import get_database, serialize_doc
from app.schemas.auth import UserCreate, UserUpdate

router = APIRouter(prefix="/users", tags=["User Management"])


@router.get("")
def list_users(
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_database),
):
    docs = list(db["users"].find({}, {"password_hash": 0}).sort("created_at", -1))
    return {"items": [serialize_doc(d) for d in docs], "total": len(docs)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_database),
):
    now = datetime.now(timezone.utc)
    user_code = f"USR-{uuid4().hex[:6].upper()}"
    doc = {
        "user_code": user_code,
        "full_name": payload.full_name,
        "email": payload.email.lower(),
        "password_hash": hash_password(payload.password),
        "role": payload.role,
        "is_active": payload.is_active,
        "last_login": None,
        "created_at": now,
    }
    try:
        res = db["users"].insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists.")

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="USER_CREATED",
        record_ref=user_code,
        details={"email": doc["email"], "role": doc["role"]},
    )
    created = db["users"].find_one({"_id": res.inserted_id}, {"password_hash": 0})
    return serialize_doc(created)


@router.patch("/{user_code}")
def update_user(
    user_code: str,
    payload: UserUpdate,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_database),
):
    user = db["users"].find_one({"user_code": user_code})
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    updates: dict = {}
    if payload.full_name is not None:
        updates["full_name"] = payload.full_name
    if payload.role is not None:
        updates["role"] = payload.role
    if payload.is_active is not None:
        updates["is_active"] = payload.is_active
    if payload.password is not None:
        updates["password_hash"] = hash_password(payload.password)

    if updates:
        db["users"].update_one({"user_code": user_code}, {"$set": updates})
        audit_updates = {k: v for k, v in updates.items() if k != "password_hash"}
        record_audit_event(
            db,
            actor_id=current_user["user_code"],
            actor_email=current_user["email"],
            event_type="USER_UPDATED",
            record_ref=user_code,
            details=audit_updates,
        )

    updated = db["users"].find_one({"user_code": user_code}, {"password_hash": 0})
    return serialize_doc(updated)
