import math
import re
from typing import Any
from pymongo.database import Database
from app.chatbot.embeddings import embedding_service
from app.chatbot.security import redact_secrets, sanitize_untrusted_text
from app.core.config import resolve_chatbot_config


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9_\-]{2,}", (text or "").lower())}


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return float(dot / (na * nb))


def _keyword_score(query_tokens: set[str], chunk_text: str, title: str, section: str) -> float:
    if not query_tokens:
        return 0.0
    doc_tokens = _tokenize(f"{title} {section} {chunk_text}")
    if not doc_tokens:
        return 0.0
    overlap = len(query_tokens & doc_tokens)
    title_bonus = 0.25 * len(query_tokens & _tokenize(f"{title} {section}"))
    return min(1.0, (overlap + title_bonus) / max(1.0, math.sqrt(len(query_tokens) * 3.0)))


def retrieve_relevant_chunks(
    db: Database,
    *,
    query: str,
    user_role: str,
    top_k: int | None = None,
    similarity_threshold: float | None = None,
    source_types: list[str] | None = None,
) -> dict[str, Any]:
    """
    Role-filtered hybrid RAG retrieval over persistent MongoDB chunks.
    Note: Local MongoDB 8.0.4 uses MongoDB $text + pre-filtered persisted embedding cosine scoring
    ('local_mongodb_hybrid'), rather than Atlas $vectorSearch.
    """
    cfg = resolve_chatbot_config(db)
    effective_top_k = top_k or int(cfg["top_k"])
    effective_threshold = float(cfg["similarity_threshold"] if similarity_threshold is None else similarity_threshold)
    clean_query = redact_secrets(query).strip()
    if not clean_query:
        return {
            "chunks": [],
            "vector_backend": "local_mongodb_hybrid",
            "embedding_provider": cfg["embedding_provider"],
            "embedding_model": cfg["embedding_model"],
            "embedding_fallback": False,
        }

    base_filter: dict[str, Any] = {"allowed_roles": user_role}
    if source_types:
        base_filter["source_type"] = {"$in": list(source_types)}

    # Check whether persisted chunks mostly use fallback or Gemini vectors
    emb_res = embedding_service.embed_texts([clean_query], task_type="RETRIEVAL_QUERY", db=db)
    query_vec = emb_res.vectors[0] if emb_res.vectors else []

    # Step 1: Collect candidate chunks via MongoDB $text index + bounded RBAC-filtered pool
    candidates_by_id: dict[str, dict[str, Any]] = {}
    try:
        text_cursor = (
            db["chatbot_document_chunks"]
            .find({**base_filter, "$text": {"$search": clean_query}}, {"score": {"$meta": "textScore"}})
            .sort([("score", {"$meta": "textScore"})])
            .limit(40)
        )
        for doc in text_cursor:
            candidates_by_id[doc["chunk_id"]] = doc
    except Exception:
        # $text index may not exist in ad-hoc test DBs unless ensure_indexes ran; fallback safely
        pass

    # Also load active RBAC-authorized chunks up to bounded ceiling for semantic coverage
    for doc in db["chatbot_document_chunks"].find(base_filter).limit(300):
        candidates_by_id.setdefault(doc["chunk_id"], doc)

    if not candidates_by_id:
        return {
            "chunks": [],
            "vector_backend": "local_mongodb_hybrid",
            "embedding_provider": emb_res.provider,
            "embedding_model": emb_res.model,
            "embedding_fallback": emb_res.is_fallback,
            "embedding_warning": emb_res.warning,
        }

    query_tokens = _tokenize(clean_query)
    scored: list[dict[str, Any]] = []
    for doc in candidates_by_id.values():
        chunk_vec = doc.get("embedding") or []
        same_provider = (doc.get("embedding_provider") == emb_res.provider) and len(chunk_vec) == len(query_vec)
        vec_sim = _cosine_similarity(query_vec, chunk_vec) if same_provider else 0.0
        kw_sim = _keyword_score(query_tokens, doc.get("content", ""), doc.get("doc_title", ""), doc.get("section", ""))
        text_meta = float(doc.get("score") or 0.0)
        text_norm = min(1.0, text_meta / 5.0) if text_meta > 0 else 0.0
        # Hybrid weighting favors semantic similarity when same vector space, backed by lexical score
        if same_provider:
            combined = (0.68 * max(0.0, vec_sim)) + (0.32 * max(kw_sim, text_norm))
        else:
            combined = max(kw_sim, text_norm)

        if combined < effective_threshold and kw_sim < 0.25:
            continue

        scored.append({
            "chunk_id": doc["chunk_id"],
            "document_id": doc["document_id"],
            "doc_title": doc.get("doc_title", "Documentation"),
            "source_type": doc.get("source_type", "documentation"),
            "source_path": doc.get("source_path", ""),
            "section": doc.get("section", "General"),
            "classification": doc.get("classification", "public_employee"),
            "content": sanitize_untrusted_text(doc.get("content", ""), max_chars=1600),
            "semantic_score": round(max(0.0, vec_sim), 4),
            "keyword_score": round(max(kw_sim, text_norm), 4),
            "score": round(combined, 4),
        })

    scored.sort(key=lambda item: item["score"], reverse=True)

    # Suppress near-duplicate chunks and limit per-document flooding cleanly
    selected: list[dict[str, Any]] = []
    seen_prefixes: set[str] = set()
    per_doc_count: dict[str, int] = {}
    for item in scored:
        prefix = re.sub(r"\s+", " ", item["content"][:140].lower()).strip()
        if prefix in seen_prefixes:
            continue
        doc_id = item["document_id"]
        if per_doc_count.get(doc_id, 0) >= 3 and len(scored) > effective_top_k:
            continue
        seen_prefixes.add(prefix)
        per_doc_count[doc_id] = per_doc_count.get(doc_id, 0) + 1
        selected.append(item)
        if len(selected) >= effective_top_k:
            break

    return {
        "chunks": selected,
        "vector_backend": "local_mongodb_hybrid",
        "embedding_provider": emb_res.provider,
        "embedding_model": emb_res.model,
        "embedding_fallback": emb_res.is_fallback,
        "embedding_warning": emb_res.warning,
    }
