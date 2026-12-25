from datetime import datetime, timezone
import hashlib
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pymongo.database import Database
from app.api.deps import get_current_user
from app.audit.logger import record_audit_event
from app.core.config import get_settings
from app.core.security import create_access_token, resolve_access_status, verify_password
from app.database.mongodb import get_database, serialize_doc
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserPreferences,
    UserPublic,
    VerifyEmailRequest,
    VerifyResetOtpRequest,
)
from app.services.password_reset_service import (
    change_authenticated_password,
    complete_password_reset,
    request_password_reset_otp,
    verify_password_reset_otp,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def resolve_user_preferences(doc: dict) -> UserPreferences:
    prefs = doc.get("preferences") or {}
    raw_theme = str(prefs.get("theme") or "dark").strip().lower()
    theme_val = raw_theme if raw_theme in ("dark", "light") else "dark"
    is_explicit = bool(prefs.get("theme_explicit", False))
    return UserPreferences(theme=theme_val, is_default=not is_explicit)  # type: ignore[arg-type]


def _to_user_public(doc: dict) -> UserPublic:
    s = serialize_doc(doc) or {}
    return UserPublic(
        id=s.get("_id") or s.get("id", ""),
        user_code=s["user_code"],
        full_name=s["full_name"],
        email=s["email"],
        role=s["role"],
        is_active=s.get("is_active", True),
        email_verified=bool(s.get("email_verified", s.get("role") != "Delivery Agent")),
        access_status=resolve_access_status(s),  # type: ignore[arg-type]
        access_updated_at=s.get("access_updated_at"),
        access_updated_by=s.get("access_updated_by"),
        last_login=s.get("last_login"),
        created_at=s["created_at"],
        preferences=resolve_user_preferences(doc),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Database = Depends(get_database)):
    user = db["users"].find_one({"email": payload.email.lower()})
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if resolve_access_status(user) == "denied" or not user.get("is_active", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied by administrator. Your account is currently restricted.",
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
        "token_version": int(user.get("token_version", 0)),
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
    return _to_user_public(current_user)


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


@router.post("/verify-email")
def verify_employee_email(payload: VerifyEmailRequest, db: Database = Depends(get_database)):
    raw_token = payload.token.strip()
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)

    tok = db["email_verification_tokens"].find_one({"token_hash": token_hash})
    if not tok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid email verification token.")
    if tok.get("used") is True:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This email verification link has already been used.")

    expires_at = tok.get("expires_at")
    if isinstance(expires_at, datetime):
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This email verification link has expired. Ask an Administrator to resend verification.",
            )

    claimed = db["email_verification_tokens"].find_one_and_update(
        {"_id": tok["_id"], "used": False},
        {"$set": {"used": True, "used_at": now}},
    )
    if claimed is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This email verification link has already been used.")

    user_code = tok["user_code"]
    target_email = str(tok["email"]).strip().lower()
    user = db["users"].find_one({"user_code": user_code})
    if not user or str(user.get("email") or "").strip().lower() != target_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification token does not match the employee's current email address.",
        )

    db["users"].update_one(
        {"user_code": user_code, "email": target_email},
        {"$set": {"email_verified": True, "email_verified_at": now}},
    )
    db["email_deliveries"].update_many(
        {
            "recipient_agent_id": user_code,
            "dedup_active": True,
            "recipient_email": {"$ne": target_email},
        },
        {"$set": {"dedup_active": False}},
    )

    record_audit_event(
        db,
        actor_id=user_code,
        actor_email=target_email,
        event_type="EMPLOYEE_EMAIL_VERIFIED",
        record_ref=user_code,
        details={
            "verification_id": tok.get("verification_id"),
            "email": target_email,
            "verified_at": now.isoformat(),
        },
    )
    return {
        "verified": True,
        "user_code": user_code,
        "email": target_email,
        "verified_at": now.isoformat(),
        "message": f"Email address {target_email} is now verified for account {user_code}.",
    }


@router.post("/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Database = Depends(get_database),
):
    client_ip = request.client.host if request.client else "unknown"
    return request_password_reset_otp(db, email=str(payload.email), client_ip=client_ip)


@router.post("/verify-reset-otp")
def verify_reset_otp(
    payload: VerifyResetOtpRequest,
    request: Request,
    db: Database = Depends(get_database),
):
    client_ip = request.client.host if request.client else "unknown"
    return verify_password_reset_otp(
        db,
        email=str(payload.email),
        otp=payload.otp,
        client_ip=client_ip,
    )


@router.post("/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    db: Database = Depends(get_database),
):
    return complete_password_reset(
        db,
        reset_token=payload.reset_token,
        new_password=payload.new_password,
        confirm_password=payload.confirm_password,
    )


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    return change_authenticated_password(
        db,
        user=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        confirm_password=payload.confirm_password,
    )
