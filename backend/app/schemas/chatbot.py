from typing import Any, Literal
from pydantic import BaseModel, Field


class ConversationCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)


class ConversationRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class ChatMessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class MessageFeedbackRequest(BaseModel):
    rating: Literal["helpful", "unhelpful"]
    comment: str | None = Field(default=None, max_length=500)


class KnowledgeReindexResponse(BaseModel):
    document_id: str
    job_id: str
    status: str
    chunk_count: int


class ChatSourceOut(BaseModel):
    title: str
    source_type: str
    reference: str
    section: str
    relevance: float | None = None
    origin_kind: Literal["project_documentation", "live_operational_data", "ai_explanation"] = "project_documentation"


class ChatMessageOut(BaseModel):
    message_id: str
    conversation_id: str
    user_code: str
    role: Literal["user", "assistant"]
    content: str
    sources: list[ChatSourceOut] = Field(default_factory=list)
    retrieval_meta: dict[str, Any] = Field(default_factory=dict)
    feedback: dict[str, Any] | None = None
    created_at: str
