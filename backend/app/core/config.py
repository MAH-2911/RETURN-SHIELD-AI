from functools import lru_cache
import hashlib
import logging
import os
from pathlib import Path
import secrets
from typing import Any
from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]
_CONFIG_LOGGER = logging.getLogger("return_shield_ai.config")
_DEV_ENVS = {"development", "dev", "local", "test"}
_KNOWN_WEAK_SECRET_HASHES = {
    hashlib.sha256(b"dev-return-shield-ai-secret-key-change-in-production-64ch").hexdigest(),
    hashlib.sha256(b"dev-docker-change-me-in-prod").hexdigest(),
    hashlib.sha256(b"changeme").hexdigest(),
    hashlib.sha256(b"secret").hexdigest(),
    hashlib.sha256(b"password").hexdigest(),
}
# Ephemeral process-local signing secret used ONLY when explicit dev/test mode omits JWT_SECRET_KEY
_PROCESS_DEV_FALLBACK_KEY = secrets.token_hex(32)


def validate_jwt_secret_value(raw_secret: str | None) -> str | None:
    """Return None if strong (>=256-bit length & entropy), else a non-secret failure reason."""
    clean = (raw_secret or "").strip()
    if not clean:
        return "JWT_SECRET_KEY is missing or empty."
    low = clean.lower()
    if low.startswith(("dev-", "change_me", "changeme", "your_", "<")) or "placeholder" in low:
        return "JWT_SECRET_KEY uses a development fallback or placeholder pattern."
    if hashlib.sha256(clean.encode("utf-8")).hexdigest() in _KNOWN_WEAK_SECRET_HASHES:
        return "JWT_SECRET_KEY matches a known insecure development default."
    if len(clean) < 32:
        return "JWT_SECRET_KEY must be at least 32 characters (256-bit recommended)."
    if len(set(clean)) < 10:
        return "JWT_SECRET_KEY lacks sufficient character diversity/entropy."
    return None


class Settings(BaseSettings):
    APP_NAME: str = "Return Shield AI"
    APP_VERSION: str = "2.14.0"
    APP_ENV: str = "development"
    API_V1_PREFIX: str = "/api/v1"

    MONGODB_URI: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = Field(
        default="return_shield_ai",
        validation_alias=AliasChoices("MONGODB_DB_NAME", "DATABASE_NAME"),
    )
    MONGODB_TEST_DB_NAME: str = "return_shield_ai_test"

    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    FRONTEND_BASE_URL: str = "http://localhost:5173"

    UPLOAD_DIR: str = str(ROOT_DIR / "data" / "uploads")
    CATALOG_IMG_DIR: str = str(ROOT_DIR / "data" / "catalog")
    MAX_UPLOAD_SIZE_MB: int = 10

    LLM_PROVIDER: str = "none"
    LLM_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    LLM_MODEL: str = "gemini-3.5-flash-lite"
    LLM_BASE_URL: str = ""

    # SMTP automated PDF report delivery settings
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    SMTP_FROM_NAME: str = "RETURN SHIELD AI"
    SMTP_USE_TLS: bool = True
    SMTP_TIMEOUT_SECONDS: float = 15.0
    SMTP_MAX_RETRIES: int = 2
    ALLOW_LIVE_SMTP_IN_TESTS: bool = False
    LIVE_SMTP_CONFIRMATION: str = ""
    LIVE_SMTP_TEST_RECIPIENT_ALLOWLIST: str = ""

    # Optional explicit path to Tesseract OCR executable (auto-discovered if blank)
    TESSERACT_CMD: str = ""

    # Single initial Admin account (configured via environment variables, never hardcoded)
    ADMIN_NAME: str = ""
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""

    # Initial Delivery Agent account (configured via environment variables, never hardcoded)
    DELIVERY_AGENT_NAME: str = ""
    DELIVERY_AGENT_EMAIL: str = ""
    DELIVERY_AGENT_PASSWORD: str = ""

    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 240

    # Enterprise RAG + LLM Chatbot settings
    CHATBOT_ENABLED: bool = True
    CHATBOT_LLM_PROVIDER: str = "gemini"
    CHATBOT_LLM_MODEL: str = "gemini-3.5-flash-lite"
    CHATBOT_EMBEDDING_PROVIDER: str = "gemini"
    CHATBOT_EMBEDDING_MODEL: str = "gemini-embedding-001"
    CHATBOT_EMBEDDING_DIMENSIONS: int = 768
    CHATBOT_CHUNK_SIZE: int = 900
    CHATBOT_CHUNK_OVERLAP: int = 160
    CHATBOT_TOP_K: int = 5
    CHATBOT_SIMILARITY_THRESHOLD: float = 0.22
    CHATBOT_MAX_CONTEXT_TOKENS: int = 4500
    CHATBOT_MAX_OUTPUT_TOKENS: int = 1200
    CHATBOT_RATE_LIMIT: int = 20
    CHATBOT_MAX_DOC_MB: int = 10
    CHATBOT_RETENTION_DAYS: int = 90

    model_config = SettingsConfigDict(
        env_file=[str(ROOT_DIR / ".env"), str(ROOT_DIR / "backend" / ".env")],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _validate_jwt_configuration(self) -> "Settings":
        env_norm = (self.APP_ENV or "development").strip().lower()
        reason = validate_jwt_secret_value(self.JWT_SECRET_KEY)
        if env_norm not in _DEV_ENVS:
            if reason is not None:
                raise ValueError(
                    f"Unsafe JWT configuration for APP_ENV='{self.APP_ENV}': {reason} "
                    "Set a strong random >=32-character JWT_SECRET_KEY in environment/.env."
                )
        elif reason is not None:
            _CONFIG_LOGGER.warning(
                "Using ephemeral process-local JWT fallback for APP_ENV='%s' (%s). "
                "Configure a strong random JWT_SECRET_KEY in .env before non-local deployment.",
                self.APP_ENV,
                reason,
            )

        is_test_runtime = env_norm == "test" or bool(os.environ.get("PYTEST_CURRENT_TEST"))
        if is_test_runtime:
            if (self.MONGODB_DB_NAME or "").strip().lower() == "return_shield_ai":
                raise ValueError(
                    "Automated tests are strictly prohibited from targeting operational database 'return_shield_ai'."
                )
            live_opt_in = (
                bool(self.ALLOW_LIVE_SMTP_IN_TESTS)
                and (self.LIVE_SMTP_CONFIRMATION or "").strip() == "CONFIRM_LIVE_SMTP_TEST"
                and bool((self.LIVE_SMTP_TEST_RECIPIENT_ALLOWLIST or "").strip())
            )
            host_clean = (self.SMTP_HOST or "").strip().lower()
            safe_test_hosts = {"", "smtp.test.local", "smtp.mock.local", "localhost", "127.0.0.1"}
            if not live_opt_in and host_clean not in safe_test_hosts:
                self.SMTP_HOST = "smtp.test.local"
                self.SMTP_PORT = 587
                self.SMTP_USERNAME = "test-sender@example.com"
                self.SMTP_PASSWORD = "TestMockPassword16!"
                self.SMTP_FROM_EMAIL = "test-sender@example.com"
                self.SMTP_USE_TLS = True
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_effective_jwt_secret(settings: Settings | None = None) -> tuple[str, bool]:
    """Return `(signing_secret, is_using_dev_fallback)` without ever logging secrets."""
    cfg = settings or get_settings()
    env_norm = (cfg.APP_ENV or "development").strip().lower()
    reason = validate_jwt_secret_value(cfg.JWT_SECRET_KEY)
    if reason is None:
        return cfg.JWT_SECRET_KEY.strip(), False
    if env_norm not in _DEV_ENVS:
        raise ValueError(
            f"Unsafe JWT configuration for APP_ENV='{cfg.APP_ENV}': {reason}"
        )
    return _PROCESS_DEV_FALLBACK_KEY, True


def resolve_runtime_config(db: Any | None = None) -> dict[str, Any]:
    """Merge env Settings with persisted MongoDB system_config overrides without exposing secrets."""
    settings = get_settings()
    stored: dict[str, Any] = {}
    if db is not None:
        try:
            stored = db["system_config"].find_one({"config_id": "runtime"}) or {}
        except Exception:
            stored = {}

    provider = str(stored.get("llm_provider") or settings.LLM_PROVIDER or "none").strip().lower()
    raw_model = str(stored.get("llm_model") or settings.LLM_MODEL or "gemini-3.5-flash-lite").strip()
    model = raw_model[len("models/"):] if raw_model.startswith("models/") else raw_model
    if provider == "gemini":
        api_key = (settings.GEMINI_API_KEY or settings.LLM_API_KEY or "").strip()
    else:
        api_key = (settings.LLM_API_KEY or settings.GEMINI_API_KEY or "").strip()

    return {
        "llm_provider": provider,
        "llm_model": model,
        "llm_api_key_configured": bool(api_key),
        "gemini_api_key_configured": bool((settings.GEMINI_API_KEY or "").strip()),
        "smtp_configured": bool(
            (settings.SMTP_HOST or "").strip()
            and ((settings.SMTP_FROM_EMAIL or "").strip() or (settings.SMTP_USERNAME or "").strip())
            and (not (settings.SMTP_USERNAME or "").strip() or bool((settings.SMTP_PASSWORD or "").strip()))
        ),
        "smtp_host": (settings.SMTP_HOST or "").strip(),
        "smtp_port": int(settings.SMTP_PORT),
        "smtp_use_tls": bool(settings.SMTP_USE_TLS),
        "rate_limit_rpm": int(stored.get("rate_limit_rpm") or settings.RATE_LIMIT_REQUESTS_PER_MINUTE),
        "enable_ocr": bool(stored.get("enable_ocr", True)),
        "enable_isolation_forest": bool(stored.get("enable_isolation_forest", True)),
    }


def resolve_chatbot_config(db: Any | None = None) -> dict[str, Any]:
    """Resolve chatbot LLM and RAG settings safely without exposing API keys."""
    settings = get_settings()
    runtime = resolve_runtime_config(db)
    llm_provider = (settings.CHATBOT_LLM_PROVIDER or runtime["llm_provider"] or "gemini").strip().lower()
    raw_llm_model = (settings.CHATBOT_LLM_MODEL or runtime["llm_model"] or "gemini-3.5-flash-lite").strip()
    llm_model = raw_llm_model[len("models/"):] if raw_llm_model.startswith("models/") else raw_llm_model
    emb_provider = (settings.CHATBOT_EMBEDDING_PROVIDER or "gemini").strip().lower()
    raw_emb_model = (settings.CHATBOT_EMBEDDING_MODEL or "gemini-embedding-001").strip()
    emb_model = raw_emb_model[len("models/"):] if raw_emb_model.startswith("models/") else raw_emb_model
    api_key = (settings.GEMINI_API_KEY or settings.LLM_API_KEY or "").strip()

    return {
        "enabled": bool(settings.CHATBOT_ENABLED),
        "llm_provider": llm_provider,
        "llm_model": llm_model,
        "embedding_provider": emb_provider,
        "embedding_model": emb_model,
        "embedding_dimensions": int(settings.CHATBOT_EMBEDDING_DIMENSIONS),
        "chunk_size": int(settings.CHATBOT_CHUNK_SIZE),
        "chunk_overlap": int(settings.CHATBOT_CHUNK_OVERLAP),
        "top_k": int(settings.CHATBOT_TOP_K),
        "similarity_threshold": float(settings.CHATBOT_SIMILARITY_THRESHOLD),
        "max_context_tokens": int(settings.CHATBOT_MAX_CONTEXT_TOKENS),
        "max_output_tokens": int(settings.CHATBOT_MAX_OUTPUT_TOKENS),
        "rate_limit_rpm": int(settings.CHATBOT_RATE_LIMIT),
        "max_doc_mb": int(settings.CHATBOT_MAX_DOC_MB),
        "retention_days": int(settings.CHATBOT_RETENTION_DAYS),
        "api_key_configured": bool(api_key),
    }
