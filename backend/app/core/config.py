from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    APP_NAME: str = "Return Shield AI"
    APP_VERSION: str = "2.14.0"
    APP_ENV: str = "development"
    API_V1_PREFIX: str = "/api/v1"

    MONGODB_URI: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "return_shield_ai"
    MONGODB_TEST_DB_NAME: str = "return_shield_ai_test"

    JWT_SECRET_KEY: str = "dev-return-shield-ai-secret-key-change-in-production-64ch"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    UPLOAD_DIR: str = str(ROOT_DIR / "data" / "uploads")
    CATALOG_IMG_DIR: str = str(ROOT_DIR / "data" / "catalog")
    MAX_UPLOAD_SIZE_MB: int = 10

    LLM_PROVIDER: str = "none"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = ""
    LLM_BASE_URL: str = ""

    # Optional explicit path to Tesseract OCR executable (auto-discovered if blank)
    TESSERACT_CMD: str = ""

    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 240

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
