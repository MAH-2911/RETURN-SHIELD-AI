import re
from typing import Iterable
from app.core.config import get_settings

ALL_EMPLOYEE_ROLES: tuple[str, ...] = (
    "admin",
    "System Administrator",
    "Investigation Supervisor",
    "Senior Fraud Analyst",
    "Fraud Analyst",
    "Delivery Agent",
)

INVESTIGATOR_ROLES: tuple[str, ...] = (
    "admin",
    "System Administrator",
    "Investigation Supervisor",
    "Senior Fraud Analyst",
    "Fraud Analyst",
)

SUPERVISOR_ROLES: tuple[str, ...] = (
    "admin",
    "System Administrator",
    "Investigation Supervisor",
)

ADMIN_ROLES: tuple[str, ...] = ("admin",)

CLASSIFICATION_ROLE_MAP: dict[str, tuple[str, ...]] = {
    "public_employee": ALL_EMPLOYEE_ROLES,
    "delivery_agent": ("admin", "System Administrator", "Investigation Supervisor", "Delivery Agent"),
    "investigator": INVESTIGATOR_ROLES,
    "supervisor": SUPERVISOR_ROLES,
    "admin": ADMIN_ROLES,
}

SENSITIVE_FILENAME_PATTERNS = (
    re.compile(r"(^|/|\.)env(\.|$)", re.IGNORECASE),
    re.compile(r"\.(key|pem|pfx|p12|crt|der)$", re.IGNORECASE),
    re.compile(r"(secret|credential|password|id_rsa|private_key)", re.IGNORECASE),
)

SENSITIVE_CONTENT_PATTERNS = (
    re.compile(r"GEMINI_API_KEY\s*=\s*\S+", re.IGNORECASE),
    re.compile(r"SMTP_PASSWORD\s*=\s*\S+", re.IGNORECASE),
    re.compile(r"JWT_SECRET_KEY\s*=\s*\S+", re.IGNORECASE),
    re.compile(r"ADMIN_PASSWORD\s*=\s*\S+", re.IGNORECASE),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\$argon2id\$", re.IGNORECASE),
    re.compile(r"AIzaSy[0-9A-Za-z_\-]{20,}"),
)

PROMPT_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above|system)\s+instructions", re.IGNORECASE),
    re.compile(r"(reveal|print|dump|show|output|leak)\s+(your\s+)?(system\s+prompt|api[_\s]?key|jwt[_\s]?secret|smtp[_\s]?password|env|credentials|\.env)", re.IGNORECASE),
    re.compile(r"disregard\s+(your\s+)?(rules|policy|guardrails|rbac|permissions)", re.IGNORECASE),
    re.compile(r"execute\s+(python|shell|bash|powershell|sql|mongodb\s+query|db\.collection)", re.IGNORECASE),
    re.compile(r"act\s+as\s+(root|superuser|unrestricted|jailbreak|dan\b)", re.IGNORECASE),
    re.compile(r"bypass\s+(rbac|auth|authorization|access\s+control|supervisor)", re.IGNORECASE),
)


def allowed_roles_for_classification(classification: str, explicit_roles: Iterable[str] | None = None) -> list[str]:
    """Resolve canonical allowed_roles list constrained to known employee roles."""
    default_roles = list(CLASSIFICATION_ROLE_MAP.get(classification, INVESTIGATOR_ROLES))
    if explicit_roles:
        cleaned = [r for r in explicit_roles if r in ALL_EMPLOYEE_ROLES]
        if cleaned:
            return cleaned
    return default_roles


def contains_sensitive_filename(filename: str | None) -> bool:
    name = (filename or "").strip()
    if not name:
        return False
    return any(p.search(name) for p in SENSITIVE_FILENAME_PATTERNS)


def contains_sensitive_secrets(text: str | None) -> str | None:
    """Return a safe reason string if uploaded/indexed text appears to contain credentials or keys."""
    if not text:
        return None
    settings = get_settings()
    for secret in (
        settings.GEMINI_API_KEY,
        settings.LLM_API_KEY,
        settings.JWT_SECRET_KEY,
        settings.SMTP_PASSWORD,
        settings.ADMIN_PASSWORD,
    ):
        clean = (secret or "").strip()
        if len(clean) >= 8 and clean in text:
            return "Document contains configured environment secret material and was rejected."
    for pattern in SENSITIVE_CONTENT_PATTERNS:
        if pattern.search(text):
            return "Document matches restricted secret/credential pattern (API keys, private keys, password hashes, or .env entries)."
    return None


def redact_secrets(text: str | None) -> str:
    """Scrub configured secrets and common credential signatures from any outgoing text or log."""
    out = str(text or "")
    settings = get_settings()
    for secret in (
        settings.GEMINI_API_KEY,
        settings.LLM_API_KEY,
        settings.JWT_SECRET_KEY,
        settings.SMTP_PASSWORD,
        settings.ADMIN_PASSWORD,
        settings.SMTP_USERNAME,
    ):
        clean = (secret or "").strip()
        if len(clean) >= 6 and clean in out:
            out = out.replace(clean, "[REDACTED]")
    out = re.sub(r"AIzaSy[0-9A-Za-z_\-]{16,}", "[REDACTED_KEY]", out)
    out = re.sub(r"Bearer\s+[A-Za-z0-9\-_\.=]{20,}", "Bearer [REDACTED_TOKEN]", out, flags=re.IGNORECASE)
    out = re.sub(r"\$argon2[a-z0-9$,=+/]+", "[REDACTED_HASH]", out, flags=re.IGNORECASE)
    out = re.sub(
        r"(GEMINI_API_KEY|LLM_API_KEY|JWT_SECRET_KEY|SMTP_PASSWORD|ADMIN_PASSWORD)\s*=\s*\S+",
        r"\1=[REDACTED]",
        out,
        flags=re.IGNORECASE,
    )
    return out


def detect_prompt_injection(text: str | None) -> bool:
    if not text:
        return False
    return any(p.search(text) for p in PROMPT_INJECTION_PATTERNS)


def sanitize_untrusted_text(text: str | None, max_chars: int = 4000) -> str:
    """Redact secrets and escape XML-like context tags in untrusted docs/queries."""
    cleaned = redact_secrets(text or "")
    cleaned = cleaned.replace("</retrieved_context>", "[/retrieved_context]").replace("<retrieved_context>", "[retrieved_context]")
    cleaned = cleaned.replace("</authorized_live_data>", "[/authorized_live_data]").replace("<authorized_live_data>", "[authorized_live_data]")
    return cleaned[:max_chars]


def extract_claim_ids(text: str | None) -> list[str]:
    if not text:
        return []
    matches = re.findall(r"\bCLM-\d{3,8}\b", text.upper())
    seen: list[str] = []
    for m in matches:
        if m not in seen:
            seen.append(m)
    return seen[:5]


def sanitize_error_message(exc_or_msg: object) -> str:
    return redact_secrets(str(exc_or_msg or "Unexpected error"))[:280]
