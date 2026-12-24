from pydantic import BaseModel, Field


class BulkImportConfirmRequest(BaseModel):
    preview_id: str = Field(min_length=6, max_length=64)
    idempotency_key: str | None = Field(default=None, min_length=6, max_length=128)
