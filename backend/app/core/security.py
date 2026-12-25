from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets
from typing import Any
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from app.core.config import get_effective_jwt_secret, get_settings

# Argon2id is the default Type.ID in argon2-cffi PasswordHasher
_ph = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)

STRONG_PASSWORD_REGEX = re.compile(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,}$")


def validate_strong_password(password: str) -> str:
    """Enforce mandatory password policy on all creation, change, and reset flows."""
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValueError("Password must not exceed 128 characters.")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must include at least one uppercase letter (A-Z).")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must include at least one lowercase letter (a-z).")
    if not re.search(r"\d", password):
        raise ValueError("Password must include at least one numeric digit (0-9).")
    if not re.search(r"[^A-Za-z0-9]", password):
        raise ValueError("Password must include at least one special character.")
    if not STRONG_PASSWORD_REGEX.match(password):
        raise ValueError("Password does not meet complexity requirements.")
    return password


def generate_six_digit_otp() -> str:
    """Generate a cryptographically secure 6-digit OTP using Python's secrets module."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(email_normalized: str, otp: str) -> str:
    secret_key, _ = get_effective_jwt_secret(get_settings())
    msg = f"password_reset_otp:{email_normalized.strip().lower()}:{otp.strip()}".encode("utf-8")
    return hmac.new(secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_otp_hash(email_normalized: str, otp: str, expected_hash: str) -> bool:
    computed = hash_otp(email_normalized, otp)
    return hmac.compare_digest(computed, expected_hash)


def hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def hash_password(plain_password: str) -> str:
    return _ph.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(data: dict[str, Any], expires_minutes: int | None = None) -> str:
    settings = get_settings()
    secret_key, _ = get_effective_jwt_secret(settings)
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"iat": now, "exp": expire})
    return jwt.encode(to_encode, secret_key, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    secret_key, _ = get_effective_jwt_secret(settings)
    return jwt.decode(token, secret_key, algorithms=[settings.JWT_ALGORITHM])


def resolve_access_status(user: dict[str, Any]) -> str:
    """Safely derive 'allowed' or 'denied' even for legacy user records without access_status."""
    raw = user.get("access_status")
    if not user.get("is_active", True):
        return "denied"
    if raw in ("allowed", "denied"):
        return raw
    return "allowed"
