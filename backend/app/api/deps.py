from typing import Any
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.database import Database
from app.core.security import decode_access_token, resolve_access_status
from app.database.mongodb import get_database, serialize_doc


security_scheme = HTTPBearer(auto_error=False)


def authenticate_token_user(token: str, db: Database) -> dict[str, Any]:
    """Validate a JWT access token, check account active/allowed status and token_version, and return serialized user."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials missing.",
        )
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        )

    user_code = str(payload.get("user_code") or "").strip()
    email = str(payload.get("email") or "").strip().lower()
    if not user_code and not email:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token.")

    # Resolve canonically by immutable user_code so stale JWT email claims never supersede MongoDB.
    user = db["users"].find_one({"user_code": user_code}) if user_code else None
    if user is None and not user_code and email:
        user = db["users"].find_one({"email": email})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found.",
        )

    access_status = resolve_access_status(user)
    if access_status == "denied" or not user.get("is_active", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. Your account access has been revoked by an administrator.",
        )

    token_version = int(payload.get("token_version", 0))
    current_version = int(user.get("token_version", 0))
    if token_version != current_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please sign in again.",
        )

    serialized = serialize_doc(user) or {}
    serialized["access_status"] = access_status
    return serialized


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials missing.",
        )
    return authenticate_token_user(credentials.credentials, db)


def require_roles(*allowed_roles: str):
    def _role_dep(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if current_user.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(allowed_roles)}.",
            )
        return current_user

    return _role_dep


require_admin = require_roles("admin", "System Administrator")
require_strict_admin = require_roles("admin")
# Only Investigation Supervisor makes final claim ACCEPT/REJECT decisions per strict RBAC workflow
require_supervisor_only = require_roles("Investigation Supervisor")
require_supervisor_or_admin = require_roles("admin", "System Administrator", "Investigation Supervisor")
# Analysts can investigate, upload evidence, run AG-01..AG-07, add notes, and forward to Supervisor
require_analyst_or_supervisor_or_admin = require_roles(
    "admin",
    "System Administrator",
    "Investigation Supervisor",
    "Senior Fraud Analyst",
    "Fraud Analyst",
)
require_investigator_or_admin = require_analyst_or_supervisor_or_admin
require_analyst_only = require_roles("Senior Fraud Analyst", "Fraud Analyst")
require_delivery_agent_only = require_roles("Delivery Agent")
