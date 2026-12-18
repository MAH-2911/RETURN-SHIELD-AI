from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
from uuid import uuid4
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from pymongo import DESCENDING
from pymongo.database import Database
from app.api.deps import get_current_user, require_strict_admin
from app.audit.logger import record_audit_event
from app.chatbot.ingestion import (
    ALLOWED_UPLOAD_EXTENSIONS,
    extract_text_from_bytes,
    index_knowledge_document,
    sync_default_knowledge_base,
)
from app.chatbot.security import (
    allowed_roles_for_classification,
    contains_sensitive_filename,
    contains_sensitive_secrets,
)
from app.chatbot.service import (
    create_conversation,
    delete_conversation,
    ensure_knowledge_base_seeded,
    get_conversation_with_messages,
    get_role_suggested_questions,
    list_conversations,
    record_message_feedback,
    rename_conversation,
    run_background_document_ingestion,
    send_chat_message,
    stream_chat_message,
)
from app.core.config import resolve_chatbot_config
from app.database.mongodb import get_database, mongo_manager, serialize_doc
from app.schemas.chatbot import (
    ChatMessageCreateRequest,
    ConversationCreateRequest,
    ConversationRenameRequest,
    MessageFeedbackRequest,
)

router = APIRouter(prefix="/chatbot", tags=["Enterprise RAG Chatbot"])


@router.get("/health")
def chatbot_health(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    """Authenticated chatbot & RAG readiness summary (never exposes API keys or secrets)."""
    ok, _lat, _err = mongo_manager.ping()
    ensure_knowledge_base_seeded(db)
    cfg = resolve_chatbot_config(db)
    doc_count = db["chatbot_knowledge_documents"].count_documents({"status": "indexed"})
    chunk_count = db["chatbot_document_chunks"].count_documents({})
    return {
        "status": "ready" if (cfg["enabled"] and ok) else "degraded",
        "enabled": cfg["enabled"],
        "mongodb_connected": ok,
        "vector_backend": "local_mongodb_hybrid",
        "atlas_vector_search": False,
        "llm_provider": cfg["llm_provider"],
        "llm_model": cfg["llm_model"],
        "embedding_provider": cfg["embedding_provider"],
        "embedding_model": cfg["embedding_model"],
        "embedding_dimensions": cfg["embedding_dimensions"],
        "api_key_configured": cfg["api_key_configured"],
        "indexed_documents": doc_count,
        "indexed_chunks": chunk_count,
        "rate_limit_rpm": cfg["rate_limit_rpm"],
    }


@router.get("/suggestions")
def chatbot_suggestions(current_user: dict = Depends(get_current_user)):
    return {
        "role": current_user.get("role"),
        "questions": get_role_suggested_questions(str(current_user.get("role") or "")),
    }


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
def create_chatbot_conversation(
    payload: ConversationCreateRequest | None = None,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    return create_conversation(db, user=current_user, title=(payload.title if payload else None))


@router.get("/conversations")
def list_chatbot_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    return list_conversations(db, user=current_user, page=page, page_size=page_size)


@router.get("/conversations/{conversation_id}")
def get_chatbot_conversation(
    conversation_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    return get_conversation_with_messages(db, conversation_id=conversation_id, user=current_user)


@router.patch("/conversations/{conversation_id}")
def rename_chatbot_conversation(
    conversation_id: str,
    payload: ConversationRenameRequest,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    return rename_conversation(db, conversation_id=conversation_id, user=current_user, title=payload.title)


@router.delete("/conversations/{conversation_id}")
def delete_chatbot_conversation(
    conversation_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    return delete_conversation(db, conversation_id=conversation_id, user=current_user)


@router.post("/conversations/{conversation_id}/messages")
def post_chatbot_message(
    conversation_id: str,
    payload: ChatMessageCreateRequest,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    return send_chat_message(db, conversation_id=conversation_id, user=current_user, content=payload.content)


@router.post("/conversations/{conversation_id}/messages/stream")
def stream_chatbot_message_sse(
    conversation_id: str,
    payload: ChatMessageCreateRequest,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    def _event_gen():
        for ev in stream_chat_message(
            db,
            conversation_id=conversation_id,
            user=current_user,
            content=payload.content,
        ):
            yield f"data: {json.dumps(ev, default=str)}\n\n"

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/messages/{message_id}/feedback")
def submit_chatbot_feedback(
    message_id: str,
    payload: MessageFeedbackRequest,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    return record_message_feedback(
        db,
        message_id=message_id,
        user=current_user,
        rating=payload.rating,
        comment=payload.comment,
    )


# --- Admin-Only Knowledge Base Management Endpoints ---


@router.get("/knowledge/documents")
def list_knowledge_documents(
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    ensure_knowledge_base_seeded(db)
    docs = list(
        db["chatbot_knowledge_documents"]
        .find({}, {"raw_text": 0})
        .sort("updated_at", DESCENDING)
    )
    return {"items": [serialize_doc(d) for d in docs]}


@router.post("/knowledge/documents", status_code=status.HTTP_202_ACCEPTED)
async def upload_knowledge_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    source_type: str = Form(default="uploaded"),
    classification: str = Form(default="investigator"),
    allowed_roles: str | None = Form(default=None),
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    filename = (file.filename or "document.txt").strip()
    if contains_sensitive_filename(filename):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Restricted file type: configuration, environment, or private key files cannot be indexed.",
        )

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format '{ext}'. Supported: PDF, DOCX, TXT, MD.",
        )

    cfg = resolve_chatbot_config(db)
    max_bytes = int(cfg["max_doc_mb"]) * 1024 * 1024
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded document is empty.")
    if len(raw) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Document exceeds maximum allowed size of {cfg['max_doc_mb']} MB.",
        )

    try:
        extracted_text = extract_text_from_bytes(filename, raw)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    secret_err = contains_sensitive_secrets(extracted_text)
    if secret_err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=secret_err)

    explicit_roles = [r.strip() for r in allowed_roles.split(",") if r.strip()] if allowed_roles else None
    resolved_roles = allowed_roles_for_classification(classification, explicit_roles)
    doc_id = f"KB-DOC-{uuid4().hex[:8].upper()}"
    job_id = f"KBJ-{uuid4().hex[:8].upper()}"
    doc_title = (title or Path(filename).stem.replace("_", " ").replace("-", " ")).strip()[:140] or filename
    now = datetime.now(timezone.utc)

    db["chatbot_knowledge_documents"].insert_one({
        "document_id": doc_id,
        "title": doc_title,
        "source_type": source_type or "uploaded",
        "source_path": f"upload://{filename}",
        "classification": classification,
        "allowed_roles": resolved_roles,
        "content_hash": "",
        "file_ext": ext,
        "file_size_bytes": len(raw),
        "raw_text": extracted_text,
        "status": "queued",
        "chunk_count": 0,
        "is_system_doc": False,
        "uploaded_by": current_user["email"],
        "created_at": now,
        "updated_at": now,
    })
    db["chatbot_ingestion_jobs"].insert_one({
        "job_id": job_id,
        "document_id": doc_id,
        "doc_title": doc_title,
        "trigger": "admin_upload",
        "status": "queued",
        "chunk_count": 0,
        "error_message": None,
        "triggered_by": current_user["email"],
        "started_at": now,
        "completed_at": None,
    })

    background_tasks.add_task(
        run_background_document_ingestion,
        db,
        document_id=doc_id,
        title=doc_title,
        source_type=source_type or "uploaded",
        source_path=f"upload://{filename}",
        classification=classification,
        allowed_roles=resolved_roles,
        raw_text=extracted_text,
        file_ext=ext,
        file_size_bytes=len(raw),
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        job_id=job_id,
        force_reindex=True,
    )

    return {
        "document_id": doc_id,
        "job_id": job_id,
        "title": doc_title,
        "classification": classification,
        "allowed_roles": resolved_roles,
        "status": "queued",
    }


@router.post("/knowledge/documents/{document_id}/reindex")
def reindex_knowledge_document(
    document_id: str,
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    doc = db["chatbot_knowledge_documents"].find_one({"document_id": document_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge document not found.")
    raw_text = str(doc.get("raw_text") or "")
    if not raw_text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Stored document source text unavailable for re-indexing.")

    res = index_knowledge_document(
        db,
        document_id=document_id,
        title=doc["title"],
        source_type=doc["source_type"],
        source_path=doc["source_path"],
        classification=doc["classification"],
        allowed_roles=doc.get("allowed_roles"),
        raw_text=raw_text,
        file_ext=doc.get("file_ext", ".md"),
        file_size_bytes=doc.get("file_size_bytes"),
        is_system_doc=bool(doc.get("is_system_doc", False)),
        uploaded_by=current_user["email"],
        trigger="admin_reindex",
        force_reindex=True,
    )
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="CHATBOT_KB_DOCUMENT_REINDEXED",
        record_ref=document_id,
        details={"title": doc["title"], "chunk_count": res["chunk_count"]},
    )
    return res


@router.delete("/knowledge/documents/{document_id}")
def delete_knowledge_document(
    document_id: str,
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    doc = db["chatbot_knowledge_documents"].find_one({"document_id": document_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge document not found.")
    db["chatbot_document_chunks"].delete_many({"document_id": document_id})
    db["chatbot_knowledge_documents"].delete_one({"document_id": document_id})
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="CHATBOT_KB_DOCUMENT_DELETED",
        record_ref=document_id,
        details={"title": doc.get("title")},
    )
    return {"deleted": True, "document_id": document_id}


@router.post("/knowledge/sync")
def sync_knowledge_base_incremental(
    force: bool = Query(default=False),
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    return sync_default_knowledge_base(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        force_reindex=force,
    )


@router.get("/knowledge/jobs")
def list_ingestion_jobs(
    limit: int = Query(default=30, ge=1, le=100),
    current_user: dict = Depends(require_strict_admin),
    db: Database = Depends(get_database),
):
    jobs = list(db["chatbot_ingestion_jobs"].find().sort("started_at", DESCENDING).limit(limit))
    return {"items": [serialize_doc(j) for j in jobs]}
