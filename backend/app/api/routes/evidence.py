from datetime import datetime, timezone
import logging
from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pymongo.database import Database
from app.api.deps import get_current_user
from app.audit.logger import record_audit_event
from app.core.config import get_settings
from app.cv.evidence import analyze_image_evidence, ensure_catalog_reference_image, find_duplicate_evidence
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import EvidenceNoteUpdate

router = APIRouter(prefix="/evidence", tags=["Visual Evidence"])
logger = logging.getLogger("return_shield_ai.evidence")

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp", "image/bmp"}
ALLOWED_EVIDENCE_CATEGORIES = {"auto", "product_evidence", "receipt_invoice", "shipping_label"}


@router.get("/{claim_id}")
def list_evidence_for_claim(
    claim_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    docs = list(db["evidence"].find({"claim_id": claim_id}).sort("uploaded_at", -1))
    return {
        "claim_id": claim_id,
        "product_sku": claim.get("product_sku"),
        "items": [serialize_doc(d) for d in docs],
    }


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_evidence(
    claim_id: str = Form(...),
    analyst_note: str = Form(default=""),
    evidence_category: str = Form(default="auto"),
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    orig_name = Path(file.filename or "evidence.png").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS or (file.content_type and file.content_type.lower() not in ALLOWED_CONTENT_TYPES):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}.",
        )

    settings = get_settings()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    if len(raw) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    ev_id = f"EVD-{uuid4().hex[:8].upper()}"
    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_filename = f"{ev_id}_{orig_name.replace(' ', '_')}"
    dest_path = upload_dir / safe_filename
    dest_path.write_bytes(raw)

    sku = claim.get("product_sku") or "WH-400BLK"
    prod = db["products"].find_one({"sku": sku})
    ref_path = ensure_catalog_reference_image(
        Path(settings.CATALOG_IMG_DIR),
        sku,
        (prod or {}).get("name", sku),
        (prod or {}).get("expected_ocr_tokens", []),
    )

    safe_category = evidence_category if evidence_category in ALLOWED_EVIDENCE_CATEGORIES else "auto"

    try:
        analysis = analyze_image_evidence(
            dest_path,
            reference_path=ref_path,
            enable_ocr=True,
            evidence_category=safe_category,
        )
    except Exception as exc:
        logger.warning("Evidence analysis failed for %s: %s", orig_name, exc)
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid or unreadable image file: {exc}")

    duplicate_matches = find_duplicate_evidence(
        db,
        claim_id=claim_id,
        sha256_hex=analysis["sha256"],
        phash_hex=analysis["phash"],
    )

    doc = {
        "evidence_id": ev_id,
        "claim_id": claim_id,
        "filename": orig_name,
        "content_type": file.content_type or "image/png",
        "evidence_category": safe_category,
        "storage_path": str(dest_path),
        "sha256": analysis["sha256"],
        "file_size_bytes": analysis["file_size_bytes"],
        "simulated_mismatch_tag": False,
        "duplicate_matches": duplicate_matches,
        "analysis": analysis,
        "analyst_note": analyst_note,
        "uploaded_by": current_user["email"],
        "uploaded_at": datetime.now(timezone.utc),
        "is_synthetic": bool(claim.get("is_synthetic", False)),
    }
    db["evidence"].insert_one(doc)

    ocr_meta = analysis.get("ocr_metadata") or {}
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="EVIDENCE_UPLOADED",
        record_ref=claim_id,
        details={
            "evidence_id": ev_id,
            "sha256": analysis["sha256"],
            "phash": analysis["phash"],
            "ocr_status": analysis.get("ocr_status"),
            "ocr_word_count": ocr_meta.get("ocr_word_count", 0),
            "detected_document_type": ocr_meta.get("detected_document_type"),
        },
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    return serialize_doc(doc)


@router.get("/file/{evidence_id}")
def get_evidence_image_file(evidence_id: str, db: Database = Depends(get_database)):
    ev = db["evidence"].find_one({"evidence_id": evidence_id})
    if not ev or not ev.get("storage_path"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence file not found.")
    fpath = Path(ev["storage_path"])
    if not fpath.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File missing on disk.")
    return FileResponse(fpath, media_type=ev.get("content_type", "image/png"), filename=ev.get("filename", fpath.name))


@router.patch("/{evidence_id}/note")
def update_evidence_note(
    evidence_id: str,
    payload: EvidenceNoteUpdate,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    ev = db["evidence"].find_one({"evidence_id": evidence_id})
    if not ev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence record not found.")
    db["evidence"].update_one({"evidence_id": evidence_id}, {"$set": {"analyst_note": payload.analyst_note}})
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="EVIDENCE_NOTE_SAVED",
        record_ref=ev["claim_id"],
        details={"evidence_id": evidence_id},
    )
    return serialize_doc(db["evidence"].find_one({"evidence_id": evidence_id}))
