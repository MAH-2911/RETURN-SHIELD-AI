from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import secrets
import time
from typing import Any
from uuid import uuid4
from fastapi import HTTPException, status
from pymongo import DESCENDING, ReturnDocument
from pymongo.database import Database
from app.audit.logger import record_audit_event
from app.core.security import (
    generate_six_digit_otp,
    hash_otp,
    hash_password,
    hash_reset_token,
    resolve_access_status,
    validate_strong_password,
    verify_otp_hash,
    verify_password,
)
from app.services.email_service import (
    send_password_changed_confirmation_email,
    send_password_reset_otp_email,
)

OTP_EXPIRY_MINUTES = 5
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60
RESET_TOKEN_EXPIRY_MINUTES = 10

_GENERIC_FORGOT_MSG = "If an account exists with this email address, a password reset verification code has been sent."

# Sliding-window rate limiters (bounded memory, cleared easily in tests)
_email_gen_buckets: dict[str, deque[float]] = defaultdict(deque)
_ip_gen_buckets: dict[str, deque[float]] = defaultdict(deque)
_email_verify_buckets: dict[str, deque[float]] = defaultdict(deque)
_ip_verify_buckets: dict[str, deque[float]] = defaultdict(deque)
_email_last_otp_ts: dict[str, float] = {}


def reset_password_recovery_rate_limits() -> None:
    _email_gen_buckets.clear()
    _ip_gen_buckets.clear()
    _email_verify_buckets.clear()
    _ip_verify_buckets.clear()
    _email_last_otp_ts.clear()


def _normalize_dt(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _check_window(bucket: dict[str, deque[float]], key: str, max_requests: int, window_seconds: int, detail: str) -> None:
    now_ts = time.time()
    q = bucket[key]
    while q and (now_ts - q[0]) >= window_seconds:
        q.popleft()
    if len(q) >= max_requests:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=detail)
    q.append(now_ts)


def request_password_reset_otp(
    db: Database,
    *,
    email: str,
    client_ip: str = "unknown",
) -> dict[str, Any]:
    email_norm = email.strip().lower()
    now_ts = time.time()

    # Enforce resend cooldown equally for known & unknown addresses to prevent account enumeration
    last_ts = _email_last_otp_ts.get(email_norm)
    if last_ts is not None and (now_ts - last_ts) < OTP_RESEND_COOLDOWN_SECONDS:
        remaining = max(1, int(OTP_RESEND_COOLDOWN_SECONDS - (now_ts - last_ts)))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait before requesting another code ({remaining}s remaining).",
            headers={"Retry-After": str(remaining)},
        )

    _check_window(
        _email_gen_buckets,
        email_norm,
        max_requests=5,
        window_seconds=900,
        detail="Too many recovery requests for this email. Please try again later.",
    )
    _check_window(
        _ip_gen_buckets,
        client_ip,
        max_requests=20,
        window_seconds=900,
        detail="Too many requests from this network address. Please try again later.",
    )

    _email_last_otp_ts[email_norm] = now_ts

    user = db["users"].find_one({"email": email_norm})
    if not user or resolve_access_status(user) == "denied" or not user.get("is_active", False):
        # Always return generic response without leaking whether account exists or is restricted
        return {"message": _GENERIC_FORGOT_MSG, "cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS}

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=OTP_EXPIRY_MINUTES)
    ttl_cleanup_at = expires_at + timedelta(hours=1)
    user_code = str(user["user_code"])

    # Invalidate prior active recovery OTPs for this employee
    db["password_reset_otps"].update_many(
        {"user_code": user_code, "consumed_at": None, "invalidated_at": None},
        {"$set": {"invalidated_at": now, "updated_at": now}},
    )

    otp_code = generate_six_digit_otp()
    otp_hash = hash_otp(email_norm, otp_code)
    reset_id = f"RST-{uuid4().hex[:10].upper()}"

    db["password_reset_otps"].insert_one({
        "reset_id": reset_id,
        "user_code": user_code,
        "email_normalized": email_norm,
        "otp_hash": otp_hash,
        "purpose": "password_reset",
        "expires_at": expires_at,
        "ttl_cleanup_at": ttl_cleanup_at,
        "attempts": 0,
        "max_attempts": OTP_MAX_ATTEMPTS,
        "verified_at": None,
        "consumed_at": None,
        "invalidated_at": None,
        "reset_token_hash": None,
        "reset_token_expires_at": None,
        "created_at": now,
        "updated_at": now,
    })

    send_password_reset_otp_email(
        db,
        user_doc=user,
        target_email=email_norm,
        otp_code=otp_code,
        reset_id=reset_id,
        expires_minutes=OTP_EXPIRY_MINUTES,
    )

    record_audit_event(
        db,
        actor_id=user_code,
        actor_email=email_norm,
        event_type="PASSWORD_RESET_OTP_REQUESTED",
        record_ref=reset_id,
        details={"expires_at": expires_at.isoformat()},
    )

    return {"message": _GENERIC_FORGOT_MSG, "cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS}


def verify_password_reset_otp(
    db: Database,
    *,
    email: str,
    otp: str,
    client_ip: str = "unknown",
) -> dict[str, Any]:
    email_norm = email.strip().lower()
    clean_otp = otp.strip()

    _check_window(
        _email_verify_buckets,
        email_norm,
        max_requests=15,
        window_seconds=900,
        detail="Too many attempts. Please request a new verification code later.",
    )
    _check_window(
        _ip_verify_buckets,
        client_ip,
        max_requests=30,
        window_seconds=900,
        detail="Too many verification attempts from this network address.",
    )

    now = datetime.now(timezone.utc)
    latest = db["password_reset_otps"].find_one(
        {"email_normalized": email_norm},
        sort=[("created_at", DESCENDING)],
    )
    if not latest:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Incorrect verification code.")

    if latest.get("consumed_at") is not None or latest.get("verified_at") is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification code has already been used. Please request a new code.",
        )

    if latest.get("invalidated_at") is not None:
        if int(latest.get("attempts", 0)) >= int(latest.get("max_attempts", OTP_MAX_ATTEMPTS)):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many attempts. Please request a new verification code.",
            )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verification code is no longer active.")

    exp = _normalize_dt(latest.get("expires_at"))
    if exp is not None and exp <= now:
        db["password_reset_otps"].update_one(
            {"_id": latest["_id"], "invalidated_at": None},
            {"$set": {"invalidated_at": now, "updated_at": now}},
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verification code expired.")

    # Atomic increment before verification prevents concurrent attempt races
    max_att = int(latest.get("max_attempts", OTP_MAX_ATTEMPTS))
    claimed = db["password_reset_otps"].find_one_and_update(
        {
            "_id": latest["_id"],
            "consumed_at": None,
            "verified_at": None,
            "invalidated_at": None,
            "attempts": {"$lt": max_att},
        },
        {"$inc": {"attempts": 1}, "$set": {"updated_at": now}},
        return_document=ReturnDocument.BEFORE,
    )
    if claimed is None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Please request a new verification code.",
        )

    new_attempts = int(claimed.get("attempts", 0)) + 1
    if not verify_otp_hash(email_norm, clean_otp, str(claimed["otp_hash"])):
        if new_attempts >= max_att:
            db["password_reset_otps"].update_one(
                {"_id": claimed["_id"]},
                {"$set": {"invalidated_at": now, "updated_at": now}},
            )
            record_audit_event(
                db,
                actor_id=str(claimed["user_code"]),
                actor_email=email_norm,
                event_type="PASSWORD_RESET_OTP_LOCKED",
                record_ref=str(claimed["reset_id"]),
                details={"attempts": new_attempts},
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many attempts. This verification code has been invalidated.",
            )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Incorrect verification code.")

    raw_reset_token = secrets.token_urlsafe(32)
    reset_token_hash = hash_reset_token(raw_reset_token)
    reset_expires = now + timedelta(minutes=RESET_TOKEN_EXPIRY_MINUTES)

    ver_claim = db["password_reset_otps"].find_one_and_update(
        {
            "_id": claimed["_id"],
            "verified_at": None,
            "consumed_at": None,
            "invalidated_at": None,
        },
        {
            "$set": {
                "verified_at": now,
                "reset_token_hash": reset_token_hash,
                "reset_token_expires_at": reset_expires,
                "updated_at": now,
            }
        },
    )
    if ver_claim is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification code has already been used.",
        )

    record_audit_event(
        db,
        actor_id=str(claimed["user_code"]),
        actor_email=email_norm,
        event_type="PASSWORD_RESET_OTP_VERIFIED",
        record_ref=str(claimed["reset_id"]),
        details={"verified_at": now.isoformat()},
    )

    return {
        "verified": True,
        "reset_token": raw_reset_token,
        "expires_in_minutes": RESET_TOKEN_EXPIRY_MINUTES,
        "message": "Verification code confirmed. You may now set your new password.",
    }


def complete_password_reset(
    db: Database,
    *,
    reset_token: str,
    new_password: str,
    confirm_password: str,
) -> dict[str, Any]:
    if new_password != confirm_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Passwords do not match.")

    try:
        validate_strong_password(new_password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    now = datetime.now(timezone.utc)
    token_hash = hash_reset_token(reset_token)
    doc = db["password_reset_otps"].find_one({"reset_token_hash": token_hash})
    if not doc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid password reset authorization token.")

    if doc.get("consumed_at") is not None or doc.get("invalidated_at") is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset authorization has already been used or invalidated.",
        )

    reset_exp = _normalize_dt(doc.get("reset_token_expires_at"))
    if reset_exp is not None and reset_exp <= now:
        db["password_reset_otps"].update_one(
            {"_id": doc["_id"]},
            {"$set": {"invalidated_at": now, "updated_at": now}},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset authorization expired. Please request a new verification code.",
        )

    user = db["users"].find_one({"user_code": doc["user_code"], "email": doc["email_normalized"]})
    if not user or resolve_access_status(user) == "denied" or not user.get("is_active", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is unavailable or access has been restricted.",
        )

    if verify_password(new_password, str(user.get("password_hash") or "")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password cannot match your current password.",
        )

    # Atomic single-use claim on reset authorization token
    consumed = db["password_reset_otps"].find_one_and_update(
        {"_id": doc["_id"], "consumed_at": None, "invalidated_at": None},
        {"$set": {"consumed_at": now, "updated_at": now}},
    )
    if consumed is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset authorization has already been used.",
        )

    new_hash = hash_password(new_password)
    db["users"].update_one(
        {"user_code": user["user_code"]},
        {
            "$set": {
                "password_hash": new_hash,
                "password_updated_at": now,
                "session_revoked_at": now,
            },
            "$inc": {"token_version": 1},
        },
    )

    # Invalidate any other recovery OTPs / sessions for this account
    db["password_reset_otps"].update_many(
        {"user_code": user["user_code"], "_id": {"$ne": doc["_id"]}, "consumed_at": None, "invalidated_at": None},
        {"$set": {"invalidated_at": now, "updated_at": now}},
    )

    record_audit_event(
        db,
        actor_id=str(user["user_code"]),
        actor_email=str(user["email"]),
        event_type="PASSWORD_RESET_COMPLETED",
        record_ref=str(doc["reset_id"]),
        details={"token_version_incremented": True, "completed_at": now.isoformat()},
    )

    email_res = send_password_changed_confirmation_email(
        db,
        user_doc=user,
        target_email=str(user["email"]),
    )

    return {
        "reset": True,
        "confirmation_email_sent": bool(email_res.get("sent")),
        "message": "Your password has been reset successfully. Existing sessions have been revoked; please sign in with your new password.",
    }


def change_authenticated_password(
    db: Database,
    *,
    user: dict[str, Any],
    current_password: str,
    new_password: str,
    confirm_password: str,
) -> dict[str, Any]:
    if new_password != confirm_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="New passwords do not match.")

    try:
        validate_strong_password(new_password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    user_doc = db["users"].find_one({"user_code": user["user_code"]})
    if not user_doc or not verify_password(current_password, str(user_doc.get("password_hash") or "")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")

    if verify_password(new_password, str(user_doc.get("password_hash") or "")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password cannot match your current password.",
        )

    now = datetime.now(timezone.utc)
    new_hash = hash_password(new_password)
    db["users"].update_one(
        {"user_code": user["user_code"]},
        {
            "$set": {
                "password_hash": new_hash,
                "password_updated_at": now,
                "session_revoked_at": now,
            },
            "$inc": {"token_version": 1},
        },
    )

    db["password_reset_otps"].update_many(
        {"user_code": user["user_code"], "consumed_at": None, "invalidated_at": None},
        {"$set": {"invalidated_at": now, "updated_at": now}},
    )

    record_audit_event(
        db,
        actor_id=str(user_doc["user_code"]),
        actor_email=str(user_doc["email"]),
        event_type="PASSWORD_CHANGED",
        record_ref=str(user_doc["user_code"]),
        details={"token_version_incremented": True, "changed_at": now.isoformat()},
    )

    send_password_changed_confirmation_email(
        db,
        user_doc=user_doc,
        target_email=str(user_doc["email"]),
    )

    return {
        "changed": True,
        "message": "Password changed successfully. Existing sessions have been invalidated; please sign in again.",
    }
