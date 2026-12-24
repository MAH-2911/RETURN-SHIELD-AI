from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
from fastapi import HTTPException, status
from pymongo.database import Database
from app.audit.logger import record_audit_event
from app.core.config import get_settings
from app.cv.evidence import (
    analyze_image_evidence,
    ensure_catalog_reference_image,
    find_duplicate_evidence,
    validate_and_inspect_image_bytes,
)
from app.database.mongodb import serialize_doc

EXT_FOR_FORMAT = {
    "PNG": ".png",
    "JPEG": ".jpg",
    "WEBP": ".webp",
    "BMP": ".bmp",
}


def persist_verified_evidence_file(
    db: Database,
    *,
    claim: dict[str, Any],
    raw: bytes,
    orig_filename: str,
    actor: dict[str, Any],
    evidence_category: str = "customer_submitted_evidence",
    evidence_source: str = "customer_submitted_bulk_import",
    uploaded_by_role: str = "Customer (Imported by Analyst)",
    analyst_note: str = "",
    evidence_description: str | None = None,
    import_id: str | None = None,
    allowed_formats: set[str] | None = None,
    max_upload_mb: int | None = None,
) -> dict[str, Any]:
    """
    Validate, analyze (pHash/dHash/OCR), store securely outside static web roots,
    persist MongoDB evidence record, and emit audit log entry.
    """
    settings = get_settings()
    size_limit = max_upload_mb or settings.MAX_UPLOAD_SIZE_MB
    try:
        fmt, canonical_mime, _w, _h = validate_and_inspect_image_bytes(
            raw,
            max_upload_mb=size_limit,
            allowed_formats=allowed_formats,
        )
    except OverflowError as exc:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    claim_id = str(claim["claim_id"])
    orig_name = Path(orig_filename or "evidence.png").name
    ext_for_fmt = EXT_FOR_FORMAT.get(fmt, ".png")
    safe_stem = "".join(c if (c.isalnum() or c in ("_", "-")) else "_" for c in Path(orig_name).stem).strip("_") or "evidence"

    ev_id = f"EVD-{uuid4().hex[:8].upper()}"
    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest_path = upload_dir / f"{ev_id}_{safe_stem}{ext_for_fmt}"
    dest_path.write_bytes(raw)

    sku = claim.get("product_sku") or "WH-400BLK"
    prod = db["products"].find_one({"sku": sku})
    ref_path = ensure_catalog_reference_image(
        Path(settings.CATALOG_IMG_DIR),
        sku,
        (prod or {}).get("name", sku),
        (prod or {}).get("expected_ocr_tokens", []),
    )

    cv_category = "product_evidence" if evidence_category == "customer_submitted_evidence" else evidence_category
    try:
        analysis = analyze_image_evidence(
            dest_path,
            reference_path=ref_path,
            enable_ocr=True,
            evidence_category=cv_category,
        )
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid or unreadable image file '{orig_name}': {exc}",
        )

    duplicate_matches = find_duplicate_evidence(
        db,
        claim_id=claim_id,
        sha256_hex=analysis["sha256"],
        phash_hex=analysis["phash"],
    )

    now = datetime.now(timezone.utc)
    doc: dict[str, Any] = {
        "evidence_id": ev_id,
        "claim_id": claim_id,
        "filename": f"{safe_stem}{ext_for_fmt}",
        "original_filename": orig_name,
        "content_type": canonical_mime,
        "verified_format": fmt,
        "evidence_category": evidence_category,
        "evidence_source": evidence_source,
        "evidence_description": (evidence_description or "").strip() or None,
        "uploaded_by_role": uploaded_by_role,
        "uploaded_by_user_code": actor["user_code"],
        "uploaded_by": actor["email"],
        "storage_path": str(dest_path),
        "sha256": analysis["sha256"],
        "file_size_bytes": analysis["file_size_bytes"],
        "simulated_mismatch_tag": False,
        "duplicate_matches": duplicate_matches,
        "analysis": analysis,
        "analyst_note": analyst_note,
        "uploaded_at": now,
        "is_synthetic": bool(claim.get("is_synthetic", False)),
    }
    if import_id:
        doc["import_id"] = import_id

    db["evidence"].insert_one(doc)

    ocr_meta = analysis.get("ocr_metadata") or {}
    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="EVIDENCE_UPLOADED",
        record_ref=claim_id,
        details={
            "evidence_id": ev_id,
            "evidence_category": evidence_category,
            "evidence_source": evidence_source,
            "original_filename": orig_name,
            "sha256": analysis["sha256"],
            "phash": analysis["phash"],
            "ocr_status": analysis.get("ocr_status"),
            "ocr_word_count": ocr_meta.get("ocr_word_count", 0),
            "detected_document_type": ocr_meta.get("detected_document_type"),
            **({"import_id": import_id} if import_id else {}),
        },
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    return serialize_doc(doc) or {}


def remove_evidence_records_and_files(db: Database, evidence_ids: list[str]) -> None:
    """Best-effort rollback helper removing evidence files and MongoDB docs on failed transaction."""
    if not evidence_ids:
        return
    docs = list(db["evidence"].find({"evidence_id": {"$in": evidence_ids}}))
    for d in docs:
        sp = d.get("storage_path")
        if sp:
            try:
                Path(sp).unlink(missing_ok=True)
            except OSError:
                pass
    db["evidence"].delete_many({"evidence_id": {"$in": evidence_ids}})
