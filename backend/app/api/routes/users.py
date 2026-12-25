from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import get_current_user, require_admin, require_strict_admin
from app.api.routes.auth import resolve_user_preferences
from app.audit.logger import record_audit_event
from app.core.security import hash_password, resolve_access_status
from app.database.mongodb import get_database, serialize_doc
from app.schemas.auth import EmployeeEmailUpdate, UserCreate, UserPreferences, UserPreferencesUpdate, UserUpdate
from app.services.email_service import create_and_send_email_verification

router = APIRouter(prefix="/users", tags=["User Management"])


def _format_employee(doc: dict) -> dict:
    s = serialize_doc(doc) or {}
    s.pop("password_hash", None)
    s.pop("token_version", None)
    s["access_status"] = resolve_access_status(doc)
    s["email_verified"] = bool(doc.get("email_verified", doc.get("role") != "Delivery Agent"))
    s["preferences"] = resolve_user_preferences(doc).model_dump()
    return s


def _update_employee_access(
    db: Database,
    *,
    user: dict,
    admin_user: dict,
    target_status: str,
) -> dict:
    user_code = user["user_code"]
    if target_status == "denied" and (
        user_code == admin_user["user_code"] or user.get("role") == "admin"
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The designated Admin cannot deny or deactivate their own Admin account.",
        )

    prev_status = resolve_access_status(user)
    now = datetime.now(timezone.utc)
    is_allowed = target_status == "allowed"

    update_ops: dict = {
        "$set": {
            "access_status": target_status,
            "is_active": is_allowed,
            "access_updated_at": now,
            "access_updated_by": admin_user["email"],
            **({"session_revoked_at": now} if not is_allowed else {}),
        }
    }
    if not is_allowed:
        update_ops["$inc"] = {"token_version": 1}

    db["users"].update_one({"user_code": user_code}, update_ops)

    record_audit_event(
        db,
        actor_id=admin_user["user_code"],
        actor_email=admin_user["email"],
        event_type="EMPLOYEE_ACCESS_ALLOWED" if is_allowed else "EMPLOYEE_ACCESS_DENIED",
        record_ref=user_code,
        details={
            "admin_id": admin_user["user_code"],
            "admin_email": admin_user["email"],
            "employee_id": user_code,
            "employee_email": user["email"],
            "previous_access_status": prev_status,
            "new_access_status": target_status,
            "action": "allow_access" if is_allowed else "deny_access",
            "timestamp": now.isoformat(),
        },
    )

    updated = db["users"].find_one({"user_code": user_code}, {"password_hash": 0})
    formatted = _format_employee(updated)  # type: ignore[arg-type]
    formatted["message"] = (
        f"Access allowed for {user['full_name']}."
        if is_allowed
        else f"Access denied for {user['full_name']} and active sessions revoked."
    )
    return formatted


@router.get("")
def list_users(
    search: str | None = Query(default=None),
    role: str | None = Query(default=None),
    access_status: str | None = Query(default=None),
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    docs = list(db["users"].find({}, {"password_hash": 0}).sort("created_at", -1))
    all_formatted = [_format_employee(d) for d in docs]

    allowed_count = sum(1 for u in all_formatted if u["access_status"] == "allowed")
    denied_count = sum(1 for u in all_formatted if u["access_status"] == "denied")

    filtered = all_formatted
    if search:
        q = search.strip().lower()
        filtered = [
            u
            for u in filtered
            if q in u.get("full_name", "").lower()
            or q in u.get("email", "").lower()
            or q in u.get("user_code", "").lower()
        ]
    if role:
        filtered = [u for u in filtered if u.get("role") == role]
    if access_status in ("allowed", "denied"):
        filtered = [u for u in filtered if u.get("access_status") == access_status]

    return {
        "items": filtered,
        "total": len(filtered),
        "summary": {
            "total": len(all_formatted),
            "allowed": allowed_count,
            "denied": denied_count,
        },
    }


@router.get("/me/preferences", response_model=UserPreferences)
def get_my_preferences(
    current_user: dict = Depends(get_current_user),
):
    return resolve_user_preferences(current_user)


@router.patch("/me/preferences")
def update_my_preferences(
    payload: UserPreferencesUpdate,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    now = datetime.now(timezone.utc)
    db["users"].update_one(
        {"user_code": current_user["user_code"]},
        {
            "$set": {
                "preferences.theme": payload.theme,
                "preferences.theme_explicit": True,
                "preferences.updated_at": now,
            }
        },
    )
    return {"theme": payload.theme}


@router.get("/{user_code}")
def get_user_detail(
    user_code: str,
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    user = db["users"].find_one({"user_code": user_code}, {"password_hash": 0})
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    employee = _format_employee(user)
    employee["decisions_recorded"] = db["analyst_decisions"].count_documents(
        {"analyst_id": user_code}
    )
    employee["claims_assigned"] = db["return_claims"].count_documents(
        {"assigned_analyst": user.get("email")}
    )
    return employee


@router.post("/{user_code}/allow-access")
def allow_employee_access(
    user_code: str,
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    user = db["users"].find_one({"user_code": user_code})
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    return _update_employee_access(db, user=user, admin_user=current_user, target_status="allowed")


@router.post("/{user_code}/deny-access")
def deny_employee_access(
    user_code: str,
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    user = db["users"].find_one({"user_code": user_code})
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    return _update_employee_access(db, user=user, admin_user=current_user, target_status="denied")


@router.patch("/{user_code}/email")
def update_employee_email(
    user_code: str,
    payload: EmployeeEmailUpdate,
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    clean_code = user_code.strip()
    if not clean_code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Employee ID is required.")

    user = db["users"].find_one({"user_code": clean_code})
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")

    if clean_code == current_user["user_code"] or user.get("role") == "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The designated Admin cannot modify their own email via this Admin endpoint.",
        )

    prev_email = str(user.get("email") or "").strip().lower()
    new_email = str(payload.email).strip().lower()
    if new_email == prev_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New email address must be different from the current email address.",
        )

    existing_dup = db["users"].find_one({"email": new_email, "user_code": {"$ne": clean_code}}, {"_id": 1})
    if existing_dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An employee with this email address already exists.",
        )

    now = datetime.now(timezone.utc)
    try:
        db["users"].update_one(
            {"user_code": clean_code},
            {
                "$set": {
                    "email": new_email,
                    "email_verified": False,
                    "email_verified_at": None,
                    "email_updated_at": now,
                    "email_updated_by": current_user["email"],
                    "previous_email": prev_email,
                },
                "$inc": {"token_version": 1},
            },
        )
        # Invalidate old-email idempotency locks so existing claims can notify the new address once verified
        db["email_deliveries"].update_many(
            {
                "recipient_agent_id": clean_code,
                "dedup_active": True,
                "recipient_email": {"$ne": new_email},
            },
            {"$set": {"dedup_active": False}},
        )
        db["return_claims"].update_many(
            {
                "assigned_delivery_agent_id": clean_code,
                "status": {"$nin": ["ACCEPTED", "REJECTED"]},
            },
            {
                "$set": {
                    "assignment_email_status": "pending",
                    "assignment_email_error": None,
                    "updated_at": now,
                }
            },
        )
        db["return_claims"].update_many(
            {
                "assigned_delivery_agent_id": clean_code,
                "forwarded_to_supervisor": True,
                "status": {"$nin": ["ACCEPTED", "REJECTED"]},
            },
            {
                "$set": {
                    "report_email_status": "pending",
                    "report_email_error": None,
                }
            },
        )
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An employee with this email address already exists.",
        )

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="EMPLOYEE_EMAIL_UPDATED",
        record_ref=clean_code,
        details={
            "admin_id": current_user["user_code"],
            "admin_email": current_user["email"],
            "employee_id": clean_code,
            "previous_email": prev_email,
            "new_email": new_email,
            "email_verified": False,
            "action": "edit_employee_email",
            "timestamp": now.isoformat(),
        },
    )

    updated = db["users"].find_one({"user_code": clean_code}, {"password_hash": 0})
    verification_info = create_and_send_email_verification(
        db,
        user_doc=updated,  # type: ignore[arg-type]
        target_email=new_email,
        actor=current_user,
        trigger_mode="admin_email_update",
    )

    formatted = _format_employee(updated)  # type: ignore[arg-type]
    formatted["verification_email_status"] = verification_info["verification_email_status"]
    formatted["verification_expires_at"] = verification_info["verification_expires_at"]
    if verification_info.get("error_message"):
        formatted["verification_error"] = verification_info["error_message"]
    formatted["message"] = (
        f"Updated email for {formatted['full_name']} ({clean_code}); verification status reset to unverified."
    )
    return formatted


@router.post("/{user_code}/resend-verification")
def resend_employee_verification_email(
    user_code: str,
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    clean_code = user_code.strip()
    user = db["users"].find_one({"user_code": clean_code}, {"password_hash": 0})
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    if user.get("email_verified") is True:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Employee email address is already verified.",
        )

    verification_info = create_and_send_email_verification(
        db,
        user_doc=user,
        target_email=str(user["email"]).strip().lower(),
        actor=current_user,
        trigger_mode="admin_resend_verification",
    )
    return {
        "user_code": clean_code,
        "email": user["email"],
        **verification_info,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_database),
):
    if payload.role == "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only one designated admin account is permitted.",
        )
    now = datetime.now(timezone.utc)
    user_code = f"USR-{uuid4().hex[:6].upper()}"
    doc = {
        "user_code": user_code,
        "full_name": payload.full_name,
        "email": payload.email.lower(),
        "password_hash": hash_password(payload.password),
        "role": payload.role,
        "is_active": payload.is_active,
        "email_verified": payload.email_verified,
        "access_status": "allowed" if payload.is_active else "denied",
        "token_version": 0,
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
        details={"email": doc["email"], "role": doc["role"], "access_status": doc["access_status"]},
    )
    created = db["users"].find_one({"_id": res.inserted_id}, {"password_hash": 0})
    return _format_employee(created)  # type: ignore[arg-type]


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

    if payload.role == "admin" and user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Users cannot be promoted to the designated admin role.",
        )
    if (user.get("role") == "admin" or user_code == current_user["user_code"]) and (
        (payload.role is not None and payload.role != user.get("role")) or payload.is_active is False
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The designated admin account cannot be demoted or deactivated.",
        )

    updates: dict = {}
    inc_updates: dict = {}
    if payload.full_name is not None:
        updates["full_name"] = payload.full_name
    if payload.role is not None:
        updates["role"] = payload.role
    if payload.is_active is not None:
        updates["is_active"] = payload.is_active
        updates["access_status"] = "allowed" if payload.is_active else "denied"
        updates["access_updated_at"] = datetime.now(timezone.utc)
        updates["access_updated_by"] = current_user["email"]
        if not payload.is_active:
            updates["session_revoked_at"] = datetime.now(timezone.utc)
            inc_updates["token_version"] = 1
    if payload.email_verified is not None:
        if payload.email_verified is True and user.get("email_verified") is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unverified email addresses must be verified via the single-use verification token workflow.",
            )
        updates["email_verified"] = payload.email_verified
    if payload.password is not None:
        updates["password_hash"] = hash_password(payload.password)
        updates["password_updated_at"] = datetime.now(timezone.utc)
        inc_updates["token_version"] = 1

    if updates or inc_updates:
        mongo_update: dict = {}
        if updates:
            mongo_update["$set"] = updates
        if inc_updates:
            mongo_update["$inc"] = inc_updates
        db["users"].update_one({"user_code": user_code}, mongo_update)
        audit_updates = {
            k: (v.isoformat() if isinstance(v, datetime) else v)
            for k, v in updates.items()
            if k != "password_hash"
        }
        record_audit_event(
            db,
            actor_id=current_user["user_code"],
            actor_email=current_user["email"],
            event_type="USER_UPDATED",
            record_ref=user_code,
            details=audit_updates,
        )

    updated = db["users"].find_one({"user_code": user_code}, {"password_hash": 0})
    return _format_employee(updated)  # type: ignore[arg-type]
