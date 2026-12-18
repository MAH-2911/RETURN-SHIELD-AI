from datetime import datetime, timedelta, timezone
import re
import time
from typing import Any, Iterator
from uuid import uuid4
from fastapi import HTTPException, status
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database
from app.audit.logger import record_audit_event
from app.chatbot.ingestion import sync_default_knowledge_base
from app.chatbot.llm import (
    check_employee_rate_limit,
    generate_grounded_reply,
    stream_grounded_reply,
)
from app.chatbot.operational_tools import gather_authorized_live_context
from app.chatbot.retrieval import retrieve_relevant_chunks
from app.chatbot.security import redact_secrets
from app.core.config import resolve_chatbot_config
from app.database.mongodb import serialize_doc

MAX_HISTORY_TURNS = 6


def ensure_knowledge_base_seeded(db: Database) -> None:
    if db["chatbot_knowledge_documents"].count_documents({}) == 0:
        sync_default_knowledge_base(db)


def get_role_suggested_questions(role: str) -> list[str]:
    if role == "Delivery Agent":
        return [
            "What is the current status of my assigned claims?",
            "How do I upload inspection evidence and submit feedback?",
            "What should I check before completing a return inspection?",
            "How does the Strict Three-Role Investigation Workflow work?",
        ]
    if role == "Investigation Supervisor":
        return [
            "Which claims are ready for supervisor review right now?",
            "Why would a claim stay in AWAITING_DELIVERY_AGENT_FEEDBACK?",
            "What are the 7 specialist agents (AG-01 to AG-07) and how do they work?",
            "How do I resend an investigation PDF report or check email delivery?",
        ]
    if role in ("admin", "System Administrator"):
        return [
            "Show current system health, MongoDB status, and OCR capabilities.",
            "How do I edit a Delivery Agent email and verify it securely?",
            "How does Knowledge Base indexing and secret protection work?",
            "Explain the RETURN SHIELD AI architecture and seven-agent pipeline.",
        ]
    return [
        "Explain the complete project architecture and seven agents (AG-01 to AG-07).",
        "How do I forward a completed investigation to the Supervisor?",
        "Why might Tesseract OCR report low confidence and how do I troubleshoot it?",
        "What does the 5-factor risk score mean and what guardrails apply?",
    ]


def _derive_conversation_title(question: str) -> str:
    clean = " ".join(redact_secrets(question).split()).strip()
    if len(clean) <= 52:
        return clean or "New Conversation"
    return clean[:49].rstrip() + "..."


def _summarize_older_messages(older: list[dict[str, Any]]) -> str:
    parts = []
    for m in older[-8:]:
        role_lbl = "User" if m.get("role") == "user" else "Assistant"
        snippet = " ".join(str(m.get("content", "")).split())[:140]
        parts.append(f"{role_lbl}: {snippet}")
    return " | ".join(parts)[:900]


def _assemble_sources(retrieved_chunks: list[dict[str, Any]], live_context: dict[str, Any], llm_provider: str) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for ch in retrieved_chunks:
        key = (ch["doc_title"], ch["section"])
        if key in seen:
            continue
        seen.add(key)
        sources.append({
            "title": ch["doc_title"],
            "source_type": ch["source_type"],
            "reference": ch.get("source_path") or ch["document_id"],
            "section": ch["section"],
            "relevance": ch["score"],
            "origin_kind": "project_documentation",
        })
    for ls in live_context.get("sources") or []:
        sources.append({
            "title": ls["title"],
            "source_type": ls["source_type"],
            "reference": ls["reference"],
            "section": ls["section"],
            "relevance": ls.get("relevance"),
            "origin_kind": "live_operational_data",
        })
    if sources:
        sources.append({
            "title": f"Grounded Synthesis ({llm_provider})",
            "source_type": "llm_synthesis",
            "reference": "RAG+RBAC Pipeline",
            "section": "Explains only retrieved documentation and authorized live state",
            "relevance": None,
            "origin_kind": "ai_explanation",
        })
    return sources


def create_conversation(db: Database, *, user: dict[str, Any], title: str | None = None) -> dict[str, Any]:
    cfg = resolve_chatbot_config(db)
    now = datetime.now(timezone.utc)
    conv_id = f"CONV-{uuid4().hex[:10].upper()}"
    doc = {
        "conversation_id": conv_id,
        "user_code": user["user_code"],
        "user_role": user["role"],
        "title": (title or "New Investigation Assistant Chat").strip()[:120],
        "summary": "",
        "message_count": 0,
        "archived": False,
        "created_at": now,
        "updated_at": now,
        "last_message_at": now,
        "expires_at": now + timedelta(days=int(cfg["retention_days"])),
    }
    db["chatbot_conversations"].insert_one(doc)
    return serialize_doc(doc) or doc


def list_conversations(db: Database, *, user: dict[str, Any], page: int = 1, page_size: int = 20) -> dict[str, Any]:
    query = {"user_code": user["user_code"], "archived": {"$ne": True}}
    total = db["chatbot_conversations"].count_documents(query)
    skip = (page - 1) * page_size
    docs = list(
        db["chatbot_conversations"]
        .find(query)
        .sort("updated_at", DESCENDING)
        .skip(skip)
        .limit(page_size)
    )
    return {
        "items": [serialize_doc(d) for d in docs],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def get_owned_conversation_or_403(db: Database, *, conversation_id: str, user: dict[str, Any]) -> dict[str, Any]:
    conv = db["chatbot_conversations"].find_one({"conversation_id": conversation_id})
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    if conv.get("user_code") != user["user_code"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. Employees can only access their own conversations.",
        )
    return conv


def get_conversation_with_messages(db: Database, *, conversation_id: str, user: dict[str, Any]) -> dict[str, Any]:
    conv = get_owned_conversation_or_403(db, conversation_id=conversation_id, user=user)
    messages = list(
        db["chatbot_messages"]
        .find({"conversation_id": conversation_id, "user_code": user["user_code"]})
        .sort("created_at", ASCENDING)
        .limit(200)
    )
    return serialize_doc({"conversation": conv, "messages": messages}) or {}


def rename_conversation(db: Database, *, conversation_id: str, user: dict[str, Any], title: str) -> dict[str, Any]:
    get_owned_conversation_or_403(db, conversation_id=conversation_id, user=user)
    clean_title = " ".join(title.split()).strip()[:120]
    if not clean_title:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Conversation title cannot be empty.")
    now = datetime.now(timezone.utc)
    db["chatbot_conversations"].update_one(
        {"conversation_id": conversation_id, "user_code": user["user_code"]},
        {"$set": {"title": clean_title, "updated_at": now}},
    )
    updated = db["chatbot_conversations"].find_one({"conversation_id": conversation_id})
    return serialize_doc(updated) or {}


def delete_conversation(db: Database, *, conversation_id: str, user: dict[str, Any]) -> dict[str, Any]:
    get_owned_conversation_or_403(db, conversation_id=conversation_id, user=user)
    db["chatbot_feedback"].delete_many({"conversation_id": conversation_id, "user_code": user["user_code"]})
    db["chatbot_messages"].delete_many({"conversation_id": conversation_id, "user_code": user["user_code"]})
    db["chatbot_conversations"].delete_one({"conversation_id": conversation_id, "user_code": user["user_code"]})
    return {"deleted": True, "conversation_id": conversation_id}


def _prepare_turn(db: Database, *, conversation_id: str, user: dict[str, Any], question: str) -> dict[str, Any]:
    conv = get_owned_conversation_or_403(db, conversation_id=conversation_id, user=user)
    cfg = resolve_chatbot_config(db)
    try:
        check_employee_rate_limit(user["user_code"], int(cfg["rate_limit_rpm"]))
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc))

    ensure_knowledge_base_seeded(db)
    clean_question = redact_secrets(question).strip()
    if not clean_question:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Message content cannot be empty.")

    all_msgs = list(
        db["chatbot_messages"]
        .find({"conversation_id": conversation_id, "user_code": user["user_code"]})
        .sort("created_at", ASCENDING)
    )
    summary = str(conv.get("summary") or "")
    if len(all_msgs) > MAX_HISTORY_TURNS:
        summary = _summarize_older_messages(all_msgs[:-MAX_HISTORY_TURNS])
        recent_history = all_msgs[-MAX_HISTORY_TURNS:]
    else:
        recent_history = all_msgs

    now = datetime.now(timezone.utc)
    user_msg_doc = {
        "message_id": f"MSG-{uuid4().hex[:10].upper()}",
        "conversation_id": conversation_id,
        "user_code": user["user_code"],
        "role": "user",
        "content": clean_question,
        "sources": [],
        "retrieval_meta": {},
        "feedback": None,
        "created_at": now,
    }
    db["chatbot_messages"].insert_one(user_msg_doc)

    rag_res = retrieve_relevant_chunks(db, query=clean_question, user_role=user["role"])
    live_ctx = gather_authorized_live_context(db, user=user, query=clean_question)
    return {
        "conv": conv,
        "clean_question": clean_question,
        "recent_history": recent_history,
        "summary": summary,
        "user_msg_doc": user_msg_doc,
        "rag_res": rag_res,
        "live_ctx": live_ctx,
        "is_first_message": len(all_msgs) == 0,
    }


def _finalize_assistant_message(
    db: Database,
    *,
    prep: dict[str, Any],
    user: dict[str, Any],
    content: str,
    provider: str,
    model: str,
    provider_status: str,
    prompt_injection_flagged: bool,
    latency_ms: float,
) -> dict[str, Any]:
    conv = prep["conv"]
    rag_res = prep["rag_res"]
    live_ctx = prep["live_ctx"]
    sources = _assemble_sources(rag_res["chunks"], live_ctx, provider)
    now = datetime.now(timezone.utc)

    assistant_doc = {
        "message_id": f"MSG-{uuid4().hex[:10].upper()}",
        "conversation_id": conv["conversation_id"],
        "user_code": user["user_code"],
        "role": "assistant",
        "content": redact_secrets(content),
        "sources": sources,
        "retrieval_meta": {
            "provider": provider,
            "model": model,
            "provider_status": provider_status,
            "embedding_provider": rag_res["embedding_provider"],
            "embedding_model": rag_res["embedding_model"],
            "embedding_fallback": rag_res["embedding_fallback"],
            "vector_backend": rag_res["vector_backend"],
            "retrieved_chunk_count": len(rag_res["chunks"]),
            "live_tools_used": live_ctx["tools_used"],
            "grounded": bool(rag_res["chunks"] or live_ctx["records"]),
            "prompt_injection_flagged": prompt_injection_flagged,
            "latency_ms": round(latency_ms, 1),
        },
        "feedback": None,
        "created_at": now,
    }
    db["chatbot_messages"].insert_one(assistant_doc)

    conv_updates: dict[str, Any] = {
        "updated_at": now,
        "last_message_at": now,
        "summary": prep["summary"],
    }
    if prep["is_first_message"] and str(conv.get("title", "")).startswith("New "):
        conv_updates["title"] = _derive_conversation_title(prep["clean_question"])

    db["chatbot_conversations"].update_one(
        {"conversation_id": conv["conversation_id"]},
        {"$set": conv_updates, "$inc": {"message_count": 2}},
    )
    return {
        "user_message": serialize_doc(prep["user_msg_doc"]),
        "assistant_message": serialize_doc(assistant_doc),
        "conversation_title": conv_updates.get("title") or conv.get("title"),
    }


def send_chat_message(db: Database, *, conversation_id: str, user: dict[str, Any], content: str) -> dict[str, Any]:
    start = time.perf_counter()
    prep = _prepare_turn(db, conversation_id=conversation_id, user=user, question=content)
    llm_res = generate_grounded_reply(
        db,
        user=user,
        question=prep["clean_question"],
        retrieved_chunks=prep["rag_res"]["chunks"],
        live_context=prep["live_ctx"],
        history=prep["recent_history"],
        conversation_summary=prep["summary"],
    )
    elapsed_ms = (time.perf_counter() - start) * 1000
    return _finalize_assistant_message(
        db,
        prep=prep,
        user=user,
        content=llm_res["content"],
        provider=llm_res["provider"],
        model=llm_res["model"],
        provider_status=llm_res["provider_status"],
        prompt_injection_flagged=bool(llm_res["prompt_injection_flagged"]),
        latency_ms=elapsed_ms,
    )


def stream_chat_message(db: Database, *, conversation_id: str, user: dict[str, Any], content: str) -> Iterator[dict[str, Any]]:
    start = time.perf_counter()
    prep = _prepare_turn(db, conversation_id=conversation_id, user=user, question=content)
    yield {"type": "user_message", "message": serialize_doc(prep["user_msg_doc"])}

    meta_info: dict[str, Any] = {
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
        "provider_status": "ok",
        "prompt_injection_flagged": False,
        "full_text": "",
    }
    for ev in stream_grounded_reply(
        db,
        user=user,
        question=prep["clean_question"],
        retrieved_chunks=prep["rag_res"]["chunks"],
        live_context=prep["live_ctx"],
        history=prep["recent_history"],
        conversation_summary=prep["summary"],
    ):
        if ev["type"] == "token":
            yield {"type": "token", "text": ev["text"]}
        elif ev["type"] == "meta":
            meta_info = ev

    elapsed_ms = (time.perf_counter() - start) * 1000
    finalized = _finalize_assistant_message(
        db,
        prep=prep,
        user=user,
        content=meta_info.get("full_text") or "",
        provider=meta_info.get("provider", "rag_fallback"),
        model=meta_info.get("model", "gemini-3.5-flash-lite"),
        provider_status=meta_info.get("provider_status", "ok"),
        prompt_injection_flagged=bool(meta_info.get("prompt_injection_flagged", False)),
        latency_ms=elapsed_ms,
    )
    yield {"type": "done", **finalized}


def record_message_feedback(
    db: Database,
    *,
    message_id: str,
    user: dict[str, Any],
    rating: str,
    comment: str | None = None,
) -> dict[str, Any]:
    msg = db["chatbot_messages"].find_one({"message_id": message_id})
    if not msg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
    if msg.get("user_code") != user["user_code"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot submit feedback on another employee's message.")
    if msg.get("role") != "assistant":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Feedback is only supported on assistant responses.")

    now = datetime.now(timezone.utc)
    clean_comment = redact_secrets(comment or "").strip()[:500] or None
    fb_doc = {
        "feedback_id": f"CFB-{uuid4().hex[:8].upper()}",
        "message_id": message_id,
        "conversation_id": msg["conversation_id"],
        "user_code": user["user_code"],
        "user_role": user["role"],
        "rating": rating,
        "comment": clean_comment,
        "created_at": now,
    }
    db["chatbot_feedback"].update_one(
        {"message_id": message_id, "user_code": user["user_code"]},
        {"$set": fb_doc},
        upsert=True,
    )
    db["chatbot_messages"].update_one(
        {"message_id": message_id},
        {"$set": {"feedback": {"rating": rating, "comment": clean_comment, "updated_at": now.isoformat()}}},
    )
    return serialize_doc(fb_doc) or fb_doc


def run_background_document_ingestion(
    db: Database,
    *,
    document_id: str,
    title: str,
    source_type: str,
    source_path: str,
    classification: str,
    allowed_roles: list[str] | None,
    raw_text: str,
    file_ext: str,
    file_size_bytes: int,
    actor_id: str,
    actor_email: str,
    job_id: str,
    force_reindex: bool = True,
) -> None:
    from app.chatbot.ingestion import index_knowledge_document

    try:
        res = index_knowledge_document(
            db,
            document_id=document_id,
            title=title,
            source_type=source_type,
            source_path=source_path,
            classification=classification,
            allowed_roles=allowed_roles,
            raw_text=raw_text,
            file_ext=file_ext,
            file_size_bytes=file_size_bytes,
            is_system_doc=False,
            uploaded_by=actor_email,
            trigger="admin_reindex" if force_reindex and db["chatbot_knowledge_documents"].find_one({"document_id": document_id, "created_at": {"$exists": True}}) else "admin_upload",
            job_id=job_id,
            force_reindex=force_reindex,
        )
        record_audit_event(
            db,
            actor_id=actor_id,
            actor_email=actor_email,
            event_type="CHATBOT_KB_DOCUMENT_INDEXED",
            record_ref=document_id,
            details={"title": title, "chunk_count": res["chunk_count"], "classification": classification},
        )
    except Exception:
        # Failure status & error_message are already persisted in chatbot_knowledge_documents & chatbot_ingestion_jobs
        pass
