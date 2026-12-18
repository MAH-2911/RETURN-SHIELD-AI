from datetime import datetime, timezone
import hashlib
import io
from pathlib import Path
import re
from typing import Any
from uuid import uuid4
from docx import Document as DocxDocument
from pypdf import PdfReader
from pymongo.database import Database
from app.audit.logger import record_audit_event
from app.chatbot.embeddings import embedding_service
from app.chatbot.security import (
    allowed_roles_for_classification,
    contains_sensitive_filename,
    contains_sensitive_secrets,
    sanitize_error_message,
)
from app.core.config import ROOT_DIR, resolve_chatbot_config

ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}

BUILTIN_KNOWLEDGE_DOCS: list[dict[str, Any]] = [
    {
        "document_id": "KB-SYS-OVERVIEW",
        "title": "RETURN SHIELD AI Platform & Seven-Agent Architecture Guide",
        "source_type": "documentation",
        "source_path": "builtin://platform-overview",
        "classification": "public_employee",
        "content": """# RETURN SHIELD AI — Platform Overview & Seven-Agent Pipeline
Return Shield AI is an enterprise Agentic E-Commerce Return Fraud Investigation & Risk Intelligence Platform built on React + TypeScript, FastAPI, MongoDB, and seven coordinated specialist agents following: DETECT -> INVESTIGATE -> EXPLAIN -> PREVENT -> LEARN.

## Seven Specialist Agents (AG-01 through AG-07)
- AG-01 Claim Analysis Agent: Validates order-vs-claim consistency, outbound vs inbound courier weight discrepancies, return reason similarity, and timeline anomalies. Missing fields (like unrecorded courier weight) score neutrally at 0.
- AG-02 Graph Investigation Agent: Uses NetworkX connected components across customers, devices, IP addresses, PIN codes, and orders to surface shared-identifier fraud clusters.
- AG-03 Visual Evidence Agent: Analyzes uploaded return evidence images using Pillow, perceptual hashing (pHash/dHash/aHash), OpenCV spatial diff against catalog reference images, duplicate SHA-256/perceptual hash cross-claim detection, and Tesseract OCR v5.5.3 with rotation recovery.
- AG-04 Behavioral Analysis Agent: Uses Scikit-learn Isolation Forest plus 90-day return rate and claim latency metrics. Customers with fewer than 3 historical orders trigger the `insufficient_history` guardrail.
- AG-05 Risk Intelligence Agent: Computes a transparent 5-factor weighted heuristic score (25% Claim Anomaly, 25% Behavioral History, 25% Visual Evidence, 15% Graph Cluster, 10% Policy Triggers). Assigning Critical (80-100) requires at least 2 independent significant risk factors unless a verified hard-evidence override applies.
- AG-06 Policy Recommendation Agent: Evaluates the active return policy (e.g., POL-v4.2) return windows, INR thresholds, mandatory inspection photo rules, and escalation guidance.
- AG-07 Explanation Agent: Uses Gemini structured generation (with deterministic clinical fallback) to synthesize OBSERVED, INFERRED, and HYPOTHESIS findings, evidence gaps, and human review requirements. Risk scores are supporting indicators, never proof of fraud; human decision authority always remains intact.
""",
    },
    {
        "document_id": "KB-SYS-WORKFLOW",
        "title": "Strict Three-Role Investigation Workflow & RBAC Matrix",
        "source_type": "manual",
        "source_path": "builtin://strict-workflow-rbac",
        "classification": "public_employee",
        "content": """# Strict Three-Role Claim Investigation & Approval Workflow
Return Shield AI enforces separation of duties across three primary operational roles plus System Admin:

1. Claim Creation & Automatic Delivery Assignment: When a return claim is created, the system atomically selects one eligible Delivery Agent randomly (`role = Delivery Agent`, `is_active = true`, `access_status = allowed`, `email_verified = true`, valid email), records assignment history, and dispatches an assignment email notification (no confidential investigation report is attached at creation).
2. Fraud Analyst (Fraud Analyst / Senior Fraud Analyst): Investigates assigned claims using AG-01 through AG-07 in the AI Investigation Workstation, inspects visual evidence and OCR output, adds analyst notes, and forwards completed investigations to the Investigation Supervisor. Analysts CANNOT accept or reject claims, change assigned delivery agents manually, or resend delivery-agent emails.
3. Delivery Agent: Views only claims assigned to their own account in the Delivery Agent Portal. Submits one locked inspection feedback record including product condition, packaging condition, observations, and at least one mandatory inspection photo. Cannot view internal risk scores, AG-01..AG-07 confidential reasoning, analyst notes, or unrelated claims.
4. Investigation Supervisor: Reviews both the Analyst's completed investigation dossier and the Delivery Agent's inspection feedback in the Supervisor Review Center. Only the Investigation Supervisor can record the final ACCEPT or REJECT decision (or request clarification/additional investigation). If Delivery Agent feedback has not been submitted yet, the claim remains in AWAITING_DELIVERY_AGENT_FEEDBACK and final decision controls stay locked.
5. Admin (`admin`): Manages Employee Access Control (allow/deny access, edit employee email with single-use verification, create accounts), Knowledge Base documents, and system configuration.
""",
    },
    {
        "document_id": "KB-SYS-DELIVERY",
        "title": "Delivery Agent Portal — Inspection Feedback & Mandatory Photo SOP",
        "source_type": "manual",
        "source_path": "builtin://delivery-agent-manual",
        "classification": "delivery_agent",
        "content": """# Delivery Agent Portal — Standard Operating Procedure
As a Delivery Agent, your portal at `/delivery-portal` lists only return claims assigned to your account.

## How to Submit Return Inspection Feedback
1. Open your assigned claim card from the Delivery Inspection Portal queue.
2. Review operational handling instructions, product SKU/name, outbound reference weight, and pickup city/PIN.
3. Select the Inspection Status, Product Condition, and Packaging Condition.
4. Upload at least one clear inspection photograph (PNG, JPG, WEBP, or BMP) using the mandatory Inspection Photo upload field and verify the preview before submitting.
5. Enter concise factual delivery/return observations and click Submit Final Feedback.

## Important Rules
- Single Submission Lock: Once submitted, final feedback is locked (`Feedback already submitted for this claim`) to prevent duplicates. If a Supervisor explicitly reopens feedback for clarification, a controlled amendment form becomes available while preserving prior feedback history.
- Operational Privacy: Delivery Agents do not see internal fraud scores or analyst investigation notes. Do not attempt to look up claims not assigned to your user code.
- If your email address changes, you must click the verification link sent to the new address before operational email dispatches resume.
""",
    },
    {
        "document_id": "KB-SYS-TROUBLESHOOTING",
        "title": "Operational Troubleshooting — Tesseract OCR, Gemini API & SMTP Email Verification",
        "source_type": "faq",
        "source_path": "builtin://troubleshooting-guide",
        "classification": "investigator",
        "content": """# Troubleshooting Guide — OCR, Gemini LLM & Email Delivery
## Why Tesseract OCR Fails or Extracts Low Confidence Text
- Blurry, dark, rotated, or non-document product photos may produce low OCR confidence (`ocr_status: low_confidence` or `empty`). AG-03 runs multi-angle rotation recovery and grayscale contrast preprocessing automatically.
- Ensure Tesseract 5.x (`Tesseract-OCR\\tesseract.exe`) is installed or `TESSERACT_CMD` is configured if running outside standard Windows paths.
- Check `/api/v1/system/health` (`tesseract_ocr_available` and `tesseract_version`) or ask an authorized user to inspect System Settings.

## Gemini API Errors (HTTP 401, 403, 404, 429, 503)
- HTTP 401/403: Verify `GEMINI_API_KEY` is configured properly in the root `.env` file (server-side only).
- HTTP 404: The configured model ID (e.g., `CHATBOT_LLM_MODEL` or `LLM_MODEL`) is unsupported or prefixed improperly; ensure valid models like `gemini-3.5-flash-lite` and `gemini-embedding-001` are used.
- HTTP 429/503/Timeout: Rate limit or transient outage. Both AG-07 and the Enterprise Chatbot fall back gracefully without crashing investigations.

## Forwarding a Claim, Generating PDFs, and Delivery Agent Email Verification
- Analysts forward completed investigations from the Workstation page using Forward to Supervisor once AG-01..AG-07 finish.
- Supervisors and Admins can inspect email delivery status (`Email Sent`, `Email Pending`, `Email Failed`, `Recipient Not Assigned`) and click Resend Email on the Reports page (`/reports`).
- When an Admin edits a Delivery Agent email in Employee Access Control (`/users`), `email_verified` resets to `false`. Operational emails are blocked with a clear error until the recipient opens `/verify-email?token=...` from the single-use verification email (valid 30 minutes).
""",
    },
    {
        "document_id": "KB-SYS-SUPERVISOR",
        "title": "Supervisor Review Center & Decision Gate Reference",
        "source_type": "manual",
        "source_path": "builtin://supervisor-manual",
        "classification": "supervisor",
        "content": """# Supervisor Review Center Manual
Supervisors access `/review-center` (`GET /api/v1/supervisor/reviews`) to oversee forwarded claims:
- Ready for Review: Analyst investigation is forwarded AND active Delivery Agent feedback has been submitted (`READY_FOR_SUPERVISOR_REVIEW`). Only here can the Supervisor issue ACCEPT or REJECT.
- Awaiting Delivery Feedback: Analyst forwarded the investigation, but the assigned Delivery Agent has not submitted their mandatory inspection photo and feedback yet (`AWAITING_DELIVERY_AGENT_FEEDBACK`).
- Reopen Feedback / Request Clarification: Supervisors can reopen Delivery Feedback or send a claim back for Additional Investigation (`ADDITIONAL_INVESTIGATION_REQUIRED`) with a documented reason, recorded in the SHA-256 audit log.
""",
    },
    {
        "document_id": "KB-SYS-ADMIN-KB",
        "title": "Admin Controls — Employee Access Control & Chatbot Knowledge Management",
        "source_type": "manual",
        "source_path": "builtin://admin-management-guide",
        "classification": "admin",
        "content": """# Admin Management Guide
Only the designated `admin` role has access to Employee Access Control (`/users`) and Knowledge Base Management (`/knowledge-base`).
- Employee Access Control: View all employees, filter by name/email/role/access status, Allow Access or Deny Access (revoking active JWT tokens immediately via `token_version` increment), create employee accounts, or click Edit Email on non-Admin accounts to update email and dispatch a single-use SHA-256 verification link.
- Knowledge Base Management: Upload PDF, DOCX, TXT, and Markdown docs with role classifications (`public_employee`, `delivery_agent`, `investigator`, `supervisor`, `admin`), inspect chunk counts and ingestion jobs, re-index individual documents, trigger incremental project doc synchronization, or delete obsolete documents. Secret files (`.env`, `.key`, `.pem`) and credential strings are blocked automatically during ingestion.
""",
    },
]


def extract_text_from_bytes(filename: str, raw: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise ValueError(f"Unsupported file type '{ext}'. Allowed formats: PDF, DOCX, TXT, Markdown.")
    if not raw:
        raise ValueError("Uploaded file is empty.")

    if ext in (".txt", ".md"):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1", errors="replace")
        return text.replace("\x00", "").strip()

    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(raw))
        pages = []
        for idx, page in enumerate(reader.pages, start=1):
            extracted = (page.extract_text() or "").strip()
            if extracted:
                pages.append(f"[Page {idx}]\n{extracted}")
        text = "\n\n".join(pages).strip()
        if not text:
            raise ValueError("No extractable text found in PDF document.")
        return text

    if ext == ".docx":
        doc = DocxDocument(io.BytesIO(raw))
        lines = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                row_txt = " | ".join(cell.text.strip() for cell in row.cells if cell.text and cell.text.strip())
                if row_txt:
                    lines.append(row_txt)
        text = "\n".join(lines).strip()
        if not text:
            raise ValueError("No extractable text found in DOCX document.")
        return text

    raise ValueError("Unsupported file format.")


def clean_extracted_text(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk_markdown_or_text(text: str, *, chunk_size: int = 900, chunk_overlap: int = 160) -> list[dict[str, str]]:
    """Heading-aware overlap chunker that suppresses exact duplicate chunks."""
    cleaned = clean_extracted_text(text)
    if not cleaned:
        return []

    sections: list[tuple[str, str]] = []
    current_heading = "Overview"
    buf: list[str] = []
    for line in cleaned.split("\n"):
        if re.match(r"^#{1,3}\s+\S", line):
            if buf:
                sections.append((current_heading, "\n".join(buf).strip()))
                buf = []
            current_heading = line.lstrip("#").strip()[:120]
        buf.append(line)
    if buf:
        sections.append((current_heading, "\n".join(buf).strip()))

    chunks: list[dict[str, str]] = []
    seen_hashes: set[str] = set()
    step = max(200, chunk_size - max(0, min(chunk_overlap, chunk_size // 2)))

    for heading, body in sections:
        if not body:
            continue
        if len(body) <= chunk_size:
            h = hashlib.sha256(body.lower().encode("utf-8")).hexdigest()
            if h not in seen_hashes:
                seen_hashes.add(h)
                chunks.append({"section": heading, "content": body})
            continue

        start = 0
        while start < len(body):
            end = min(len(body), start + chunk_size)
            if end < len(body):
                split_at = body.rfind("\n", start + step // 2, end)
                if split_at == -1:
                    split_at = body.rfind(" ", start + step // 2, end)
                if split_at > start + 120:
                    end = split_at
            part = body[start:end].strip()
            if part:
                h = hashlib.sha256(part.lower().encode("utf-8")).hexdigest()
                if h not in seen_hashes:
                    seen_hashes.add(h)
                    chunks.append({"section": heading, "content": part})
            if end >= len(body):
                break
            start = max(start + 120, end - chunk_overlap)

    return chunks


def _extract_keywords(text: str, limit: int = 20) -> list[str]:
    counts: dict[str, int] = {}
    for tok in re.findall(r"[a-z0-9_\-]{3,}", (text or "").lower()):
        counts[tok] = counts.get(tok, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
    return [w for w, _ in ranked[:limit]]


def index_knowledge_document(
    db: Database,
    *,
    document_id: str,
    title: str,
    source_type: str,
    source_path: str,
    classification: str,
    allowed_roles: list[str] | None,
    raw_text: str,
    file_ext: str = ".md",
    file_size_bytes: int | None = None,
    is_system_doc: bool = False,
    uploaded_by: str = "SYSTEM",
    trigger: str = "admin_upload",
    job_id: str | None = None,
    force_reindex: bool = False,
) -> dict[str, Any]:
    """Validate, chunk, embed, and persist a knowledge document and job audit record."""
    now = datetime.now(timezone.utc)
    jid = job_id or f"KBJ-{uuid4().hex[:8].upper()}"

    if contains_sensitive_filename(source_path):
        raise ValueError("Ingestion blocked: sensitive configuration or key filenames cannot be indexed.")
    secret_reason = contains_sensitive_secrets(raw_text)
    if secret_reason:
        raise ValueError(secret_reason)

    cleaned = clean_extracted_text(raw_text)
    if not cleaned:
        raise ValueError("Document contains no indexable text.")

    content_hash = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
    roles = allowed_roles_for_classification(classification, allowed_roles)

    existing = db["chatbot_knowledge_documents"].find_one({"document_id": document_id})
    if (
        not force_reindex
        and existing
        and existing.get("content_hash") == content_hash
        and existing.get("status") == "indexed"
        and int(existing.get("chunk_count") or 0) > 0
        and list(existing.get("allowed_roles") or []) == roles
    ):
        return {
            "document_id": document_id,
            "job_id": jid,
            "status": "unchanged",
            "chunk_count": existing["chunk_count"],
        }

    db["chatbot_ingestion_jobs"].update_one(
        {"job_id": jid},
        {
            "$set": {
                "job_id": jid,
                "document_id": document_id,
                "doc_title": title,
                "trigger": trigger,
                "status": "running",
                "chunk_count": 0,
                "error_message": None,
                "triggered_by": uploaded_by,
                "started_at": now,
                "completed_at": None,
            }
        },
        upsert=True,
    )

    db["chatbot_knowledge_documents"].update_one(
        {"document_id": document_id},
        {
            "$set": {
                "document_id": document_id,
                "title": title,
                "source_type": source_type,
                "source_path": source_path,
                "classification": classification,
                "allowed_roles": roles,
                "content_hash": content_hash,
                "file_ext": file_ext,
                "file_size_bytes": file_size_bytes if file_size_bytes is not None else len(cleaned.encode("utf-8")),
                "raw_text": cleaned,
                "status": "indexing",
                "is_system_doc": is_system_doc,
                "uploaded_by": uploaded_by,
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now, "chunk_count": 0},
        },
        upsert=True,
    )

    try:
        cfg = resolve_chatbot_config(db)
        chunks = chunk_markdown_or_text(
            cleaned,
            chunk_size=int(cfg["chunk_size"]),
            chunk_overlap=int(cfg["chunk_overlap"]),
        )
        if not chunks:
            raise ValueError("Document chunking yielded zero usable chunks.")

        texts_to_embed = [f"{title} — {c['section']}\n{c['content']}" for c in chunks]
        emb_res = embedding_service.embed_texts(texts_to_embed, task_type="RETRIEVAL_DOCUMENT", db=db)

        db["chatbot_document_chunks"].delete_many({"document_id": document_id})
        chunk_docs = []
        done_at = datetime.now(timezone.utc)
        for idx, (ch, vec) in enumerate(zip(chunks, emb_res.vectors)):
            chunk_docs.append({
                "chunk_id": f"{document_id}-CHK-{idx + 1:03d}",
                "document_id": document_id,
                "doc_title": title,
                "source_type": source_type,
                "source_path": source_path,
                "section": ch["section"],
                "classification": classification,
                "allowed_roles": roles,
                "chunk_index": idx,
                "content": ch["content"],
                "token_estimate": max(1, len(ch["content"]) // 4),
                "embedding": vec,
                "embedding_provider": emb_res.provider,
                "embedding_model": emb_res.model,
                "embedding_fallback": emb_res.is_fallback,
                "keywords": _extract_keywords(ch["content"]),
                "created_at": done_at,
            })
        if chunk_docs:
            db["chatbot_document_chunks"].insert_many(chunk_docs)

        db["chatbot_knowledge_documents"].update_one(
            {"document_id": document_id},
            {
                "$set": {
                    "status": "indexed",
                    "chunk_count": len(chunk_docs),
                    "embedding_provider": emb_res.provider,
                    "embedding_model": emb_res.model,
                    "embedding_fallback": emb_res.is_fallback,
                    "last_indexed_at": done_at,
                    "error_message": emb_res.warning,
                    "updated_at": done_at,
                }
            },
        )
        db["chatbot_ingestion_jobs"].update_one(
            {"job_id": jid},
            {
                "$set": {
                    "status": "completed",
                    "chunk_count": len(chunk_docs),
                    "embedding_provider": emb_res.provider,
                    "embedding_model": emb_res.model,
                    "error_message": emb_res.warning,
                    "completed_at": done_at,
                }
            },
        )
        return {
            "document_id": document_id,
            "job_id": jid,
            "status": "indexed",
            "chunk_count": len(chunk_docs),
            "embedding_provider": emb_res.provider,
            "embedding_model": emb_res.model,
        }
    except Exception as exc:
        err_msg = sanitize_error_message(exc)
        fail_at = datetime.now(timezone.utc)
        db["chatbot_knowledge_documents"].update_one(
            {"document_id": document_id},
            {"$set": {"status": "failed", "error_message": err_msg, "updated_at": fail_at}},
        )
        db["chatbot_ingestion_jobs"].update_one(
            {"job_id": jid},
            {"$set": {"status": "failed", "error_message": err_msg, "completed_at": fail_at}},
        )
        raise


def sync_default_knowledge_base(
    db: Database,
    *,
    actor_id: str = "SYSTEM",
    actor_email: str = "system@returnshield.in",
    force_reindex: bool = False,
) -> dict[str, Any]:
    """Incrementally index repository docs and curated operational manuals without exposing secrets."""
    docs_to_sync: list[dict[str, Any]] = list(BUILTIN_KNOWLEDGE_DOCS)

    repo_sources = [
        ("KB-REPO-README", "RETURN SHIELD AI README", "documentation", ROOT_DIR / "README.md", "public_employee"),
        ("KB-REPO-ARCH", "RETURN SHIELD AI Architecture Specification", "documentation", ROOT_DIR / "docs" / "ARCHITECTURE.md", "investigator"),
        ("KB-REPO-DEMO", "RETURN SHIELD AI Demonstration Guide", "manual", ROOT_DIR / "docs" / "DEMO_GUIDE.md", "investigator"),
    ]
    for doc_id, title, stype, path, classification in repo_sources:
        if path.exists() and path.is_file():
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
                if content.strip() and not contains_sensitive_secrets(content):
                    docs_to_sync.append({
                        "document_id": doc_id,
                        "title": title,
                        "source_type": stype,
                        "source_path": str(path.relative_to(ROOT_DIR)),
                        "classification": classification,
                        "content": content,
                    })
            except Exception:
                pass

    indexed = 0
    unchanged = 0
    failed = 0
    for item in docs_to_sync:
        try:
            res = index_knowledge_document(
                db,
                document_id=item["document_id"],
                title=item["title"],
                source_type=item["source_type"],
                source_path=item["source_path"],
                classification=item["classification"],
                allowed_roles=None,
                raw_text=item["content"],
                file_ext=".md",
                is_system_doc=True,
                uploaded_by=actor_email,
                trigger="incremental_sync" if actor_id != "SYSTEM" else "startup_sync",
                force_reindex=force_reindex,
            )
            if res["status"] == "indexed":
                indexed += 1
            else:
                unchanged += 1
        except Exception:
            failed += 1

    if actor_id != "SYSTEM":
        record_audit_event(
            db,
            actor_id=actor_id,
            actor_email=actor_email,
            event_type="CHATBOT_KB_SYNCED",
            record_ref="chatbot_knowledge_documents",
            details={"indexed": indexed, "unchanged": unchanged, "failed": failed, "force_reindex": force_reindex},
        )

    return {"total": len(docs_to_sync), "indexed": indexed, "unchanged": unchanged, "failed": failed}
