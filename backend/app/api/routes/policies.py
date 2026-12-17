from datetime import datetime, timezone
from fastapi import APIRouter, Depends, status
from pymongo.database import Database
from app.api.deps import require_investigator_or_admin, require_supervisor_or_admin
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import PolicyCreate

router = APIRouter(prefix="/policies", tags=["Policy Management"])


@router.get("")
def list_policies(
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    docs = list(db["policies"].find().sort("effective_from", -1))
    return {"items": [serialize_doc(d) for d in docs]}


@router.get("/active")
def get_active_policy_endpoint(
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    doc = db["policies"].find_one({"is_active": True})
    return serialize_doc(doc)


@router.post("", status_code=status.HTTP_201_CREATED)
def publish_policy(
    payload: PolicyCreate,
    current_user: dict = Depends(require_supervisor_or_admin),
    db: Database = Depends(get_database),
):
    existing_count = db["policies"].count_documents({})
    version = payload.version or f"POL-v4.{existing_count + 1}"
    while db["policies"].find_one({"version": version}):
        existing_count += 1
        version = f"POL-v4.{existing_count + 1}"

    now = datetime.now(timezone.utc)
    db["policies"].update_many({"is_active": True}, {"$set": {"is_active": False}})

    doc = {
        "version": version,
        "description": payload.description,
        "is_active": True,
        "effective_from": now,
        "updated_by": current_user["email"],
        "weights": payload.weights.model_dump(),
        "thresholds": payload.thresholds.model_dump(),
        "category_rules": [r.model_dump() for r in payload.category_rules],
        "is_synthetic": False,
    }
    res = db["policies"].insert_one(doc)
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="POLICY_PUBLISHED",
        record_ref=version,
        details={"thresholds": doc["thresholds"], "weights": doc["weights"]},
    )
    return serialize_doc(db["policies"].find_one({"_id": res.inserted_id}))
