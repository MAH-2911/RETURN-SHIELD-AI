from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database
from app.api.deps import get_current_user
from app.audit.logger import record_audit_event
from app.core.config import get_settings
from app.core.security import create_access_token, verify_password
from app.database.mongodb import get_database, serialize_doc
from app.schemas.auth import LoginRequest, TokenResponse, UserPublic

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _to_user_public(doc: dict) -> UserPublic:
    s = serialize_doc(doc) or {}
    return UserPublic(
        id=s.get("_id") or s.get("id", ""),
        user_code=s["user_code"],
        full_name=s["full_name"],
        email=s["email"],
        role=s["role"],
        is_active=s.get("is_active", True),
        last_login=s.get("last_login"),
        created_at=s["created_at"],
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Database = Depends(get_database)):
    user = db["users"].find_one({"email": payload.email.lower()})
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.get("is_active", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Contact System Administrator.",
        )

    now = datetime.now(timezone.utc)
    db["users"].update_one({"_id": user["_id"]}, {"$set": {"last_login": now}})
    user["last_login"] = now

    settings = get_settings()
    token = create_access_token({
        "sub": str(user["_id"]),
        "user_code": user["user_code"],
        "email": user["email"],
        "role": user["role"],
        "full_name": user["full_name"],
    })

    record_audit_event(
        db,
        actor_id=user["user_code"],
        actor_email=user["email"],
        event_type="USER_LOGIN",
        record_ref=user["user_code"],
        details={"role": user["role"]},
    )

    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=_to_user_public(user),
    )


@router.get("/me", response_model=UserPublic)
def me(current_user: dict = Depends(get_current_user)):
    return UserPublic(
        id=current_user.get("_id", ""),
        user_code=current_user["user_code"],
        full_name=current_user["full_name"],
        email=current_user["email"],
        role=current_user["role"],
        is_active=current_user.get("is_active", True),
        last_login=current_user.get("last_login"),
        created_at=current_user["created_at"],
    )


@router.post("/logout")
def logout(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="USER_LOGOUT",
        record_ref=current_user["user_code"],
        details={},
    )
    return {"message": "Logged out cleanly."}
