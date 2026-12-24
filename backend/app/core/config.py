from pathlib import Path
from functools import lru_cache
from typing import Any
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]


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

    JWT_SECRET_KEY: str = "dev-return-shield-ai-secret-key-change-in-production-64ch"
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

    # Optional explicit path to Tesseract OCR executable (auto-discovered if blank)
    TESSERACT_CMD: str = ""

    # Single initial Admin account (configured via environment variables, never hardcoded)
    ADMIN_NAME: str = ""
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""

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

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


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
