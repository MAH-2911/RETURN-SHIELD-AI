from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import ValidationError
from pymongo import DESCENDING
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import require_delivery_agent_only
from app.api.routes.events import publish_workflow_event
from app.audit.logger import record_audit_event
from app.core.config import get_settings
from app.core.workflow import (
    TERMINAL_DECISION_STATUSES,
    record_workflow_status_change,
    validate_status_transition,
)
from app.cv.evidence import (
    analyze_image_evidence,
    ensure_catalog_reference_image,
    find_duplicate_evidence,
    validate_and_inspect_image_bytes,
)
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import DeliveryAgentFeedbackCreate
from app.services.report_service import _delivery_handling_instructions

router = APIRouter(prefix="/delivery", tags=["Delivery Agent Portal"])


def _sanitize_claim_for_delivery_agent(db: Database, claim: dict, agent_user_code: str) -> dict:
    """Strictly operational view for Delivery Agent: zero risk scores, AI outputs, analyst notes, or customer PII."""
    order = db["orders"].find_one({"order_id": claim.get("order_id")}) or {}
    product = db["products"].find_one({"sku": claim.get("product_sku") or order.get("sku")}) or {}
    customer = db["customers"].find_one({"customer_id": claim.get("customer_id")}) or {}
    latest_fb = db["delivery_feedback"].find_one(
        {"claim_id": claim["claim_id"], "delivery_agent_id": agent_user_code, "is_active": True},
        sort=[("submitted_at", DESCENDING)],
    )
    if not latest_fb:
        latest_fb = db["delivery_feedback"].find_one(
            {"claim_id": claim["claim_id"], "delivery_agent_id": agent_user_code},
            sort=[("submitted_at", DESCENDING)],
        )
    outbound_weight = order.get("outbound_weight_grams")
    status_val = str(claim.get("status") or "DELIVERY_AGENT_ASSIGNED")

    return serialize_doc({
        "claim_id": claim["claim_id"],
        "order_id": claim.get("order_id"),
        "product_sku": claim.get("product_sku") or order.get("sku"),
        "product_name": claim.get("product_name") or product.get("name"),
        "return_reason_category": claim.get("return_reason_category"),
        "status": status_val,
        "assignment_status": claim.get("assignment_status", "assigned"),
        "assigned_delivery_agent_id": claim.get("assigned_delivery_agent_id"),
        "assigned_at": claim.get("assigned_at"),
        "delivery_feedback_status": claim.get("delivery_feedback_status", "pending"),
        "delivery_feedback_locked": bool(claim.get("delivery_feedback_locked", False)),
        "delivery_feedback_reopened": bool(claim.get("delivery_feedback_reopened", False)),
        "delivery_feedback_submitted_at": claim.get("delivery_feedback_submitted_at"),
        "delivery_feedback_requested_note": claim.get("delivery_feedback_requested_note"),
        "shipping_city": order.get("shipping_city") or customer.get("city") or "N/A",
        "shipping_pin": order.get("shipping_pin") or customer.get("pin_code") or "N/A",
        "outbound_weight_grams": outbound_weight,
        "handling_instructions": _delivery_handling_instructions(status_val, outbound_weight),
        "latest_feedback": latest_fb,
        "created_at": claim.get("created_at"),
        "updated_at": claim.get("updated_at"),
    }) or {}


def _get_assigned_claim_or_403(db: Database, claim_id: str, agent_user_code: str) -> dict:
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return claim not found.")
    if claim.get("assigned_delivery_agent_id") != agent_user_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. You can only access claims assigned to your Delivery Agent account.",
        )
    return claim


def _store_verified_inspection_image(
    db: Database,
    *,
    claim: dict[str, Any],
    agent_user: dict[str, Any],
    raw: bytes,
    orig_name: str,
    note: str = "Delivery inspection photo",
) -> dict[str, Any]:
    settings = get_settings()
    try:
        fmt, canonical_mime, _w, _h = validate_and_inspect_image_bytes(
            raw, max_upload_mb=settings.MAX_UPLOAD_SIZE_MB
        )
    except OverflowError as exc:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    ext_for_fmt = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "BMP": ".bmp"}.get(fmt, ".png")
    safe_base = Path(orig_name or f"inspection{ext_for_fmt}").stem.replace(" ", "_") or "inspection"
    ev_id = f"EVD-{uuid4().hex[:8].upper()}"
    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest_path = upload_dir / f"{ev_id}_{safe_base}{ext_for_fmt}"
    dest_path.write_bytes(raw)

    claim_id = claim["claim_id"]
    sku = claim.get("product_sku") or "WH-400BLK"
    prod = db["products"].find_one({"sku": sku})
    ref_path = ensure_catalog_reference_image(
        Path(settings.CATALOG_IMG_DIR),
        sku,
        (prod or {}).get("name", sku),
        (prod or {}).get("expected_ocr_tokens", []),
    )
    try:
        analysis = analyze_image_evidence(
            dest_path,
            reference_path=ref_path,
            enable_ocr=True,
            evidence_category="product_evidence",
        )
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid image file: {exc}")

    # Block Delivery Agents from re-uploading identical image bytes previously submitted by customer/analyst on this claim
    prior_same_bytes = db["evidence"].find_one({
        "claim_id": claim_id,
        "sha256": analysis["sha256"],
        "uploaded_by_role": {"$ne": "Delivery Agent"},
        "evidence_category": {"$ne": "delivery_inspection_evidence"},
    })
    if prior_same_bytes is not None:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image matches previously uploaded customer/analyst evidence and cannot be reused as independent Delivery Agent inspection evidence.",
        )

    duplicate_matches = find_duplicate_evidence(
        db,
        claim_id=claim_id,
        sha256_hex=analysis["sha256"],
        phash_hex=analysis["phash"],
    )

    now = datetime.now(timezone.utc)
    doc = {
        "evidence_id": ev_id,
        "claim_id": claim_id,
        "filename": f"{safe_base}{ext_for_fmt}",
        "content_type": canonical_mime,
        "verified_format": fmt,
        "evidence_category": "delivery_inspection_evidence",
        "evidence_source": "delivery_agent_inspection",
        "storage_path": str(dest_path),
        "sha256": analysis["sha256"],
        "file_size_bytes": analysis["file_size_bytes"],
        "simulated_mismatch_tag": False,
        "duplicate_matches": duplicate_matches,
        "analysis": analysis,
        "analyst_note": "",
        "delivery_note": note,
        "uploaded_by": agent_user["email"],
        "uploaded_by_user_code": agent_user["user_code"],
        "uploaded_by_role": "Delivery Agent",
        "uploaded_at": now,
        "is_synthetic": bool(claim.get("is_synthetic", False)),
    }
    db["evidence"].insert_one(doc)
    record_audit_event(
        db,
        actor_id=agent_user["user_code"],
        actor_email=agent_user["email"],
        event_type="DELIVERY_INSPECTION_IMAGE_UPLOADED",
        record_ref=claim_id,
        details={
            "evidence_id": ev_id,
            "verified_format": fmt,
            "sha256": analysis["sha256"],
            "file_size_bytes": analysis["file_size_bytes"],
        },
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    return doc


def _cleanup_created_evidence(db: Database, created_docs: list[dict[str, Any]]) -> None:
    for ev in created_docs:
        path_str = ev.get("storage_path")
        if path_str:
            try:
                Path(path_str).unlink(missing_ok=True)
            except OSError:
                pass
        db["evidence"].delete_one({"evidence_id": ev.get("evidence_id")})


@router.get("/claims")
def list_assigned_claims(
    current_user: dict = Depends(require_delivery_agent_only),
    db: Database = Depends(get_database),
):
    claims = list(
        db["return_claims"]
        .find({"assigned_delivery_agent_id": current_user["user_code"]})
        .sort("assigned_at", DESCENDING)
    )
    return {
        "items": [_sanitize_claim_for_delivery_agent(db, c, current_user["user_code"]) for c in claims],
        "total": len(claims),
    }


@router.get("/claims/{claim_id}")
def get_assigned_claim_detail(
    claim_id: str,
    current_user: dict = Depends(require_delivery_agent_only),
    db: Database = Depends(get_database),
):
    agent_code = current_user["user_code"]
    claim = _get_assigned_claim_or_403(db, claim_id, agent_code)

    feedback_history = list(
        db["delivery_feedback"]
        .find({"claim_id": claim_id, "delivery_agent_id": agent_code})
        .sort([("version", DESCENDING), ("submitted_at", DESCENDING)])
    )
    own_evidence = list(
        db["evidence"]
        .find(
            {"claim_id": claim_id, "uploaded_by_user_code": agent_code},
            {
                "evidence_id": 1,
                "filename": 1,
                "content_type": 1,
                "verified_format": 1,
                "uploaded_at": 1,
                "file_size_bytes": 1,
                "uploaded_by_user_code": 1,
            },
        )
        .sort("uploaded_at", DESCENDING)
    )
    return serialize_doc({
        "claim": _sanitize_claim_for_delivery_agent(db, claim, agent_code),
        "feedback_history": feedback_history,
        "evidence": own_evidence,
    })


@router.post("/claims/{claim_id}/feedback", status_code=status.HTTP_201_CREATED)
@router.put("/claims/{claim_id}/feedback")
async def submit_or_update_delivery_feedback(
    claim_id: str,
    request: Request,
    current_user: dict = Depends(require_delivery_agent_only),
    db: Database = Depends(get_database),
):
    agent_code = current_user["user_code"]
    claim = _get_assigned_claim_or_403(db, claim_id, agent_code)

    if claim.get("status") in TERMINAL_DECISION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Claim '{claim_id}' is already finalized ({claim.get('status')}); feedback can no longer be modified.",
        )

    reopened = bool(claim.get("delivery_feedback_reopened", False))
    existing_active = db["delivery_feedback"].find_one({"claim_id": claim_id, "is_active": True})
    if (existing_active is not None or bool(claim.get("delivery_feedback_locked", False))) and not reopened:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Feedback already submitted for this claim.",
        )

    # Parse either JSON payload or multipart/form-data (atomic image + feedback upload)
    content_type = (request.headers.get("content-type") or "").lower()
    created_multipart_docs: list[dict[str, Any]] = []
    evidence_ids_input: list[str] = []

    if "multipart/form-data" in content_type:
        form = await request.form()
        raw_files: list[UploadFile] = []
        for field_name in ("files", "file"):
            for item in form.getlist(field_name):
                if hasattr(item, "read") and getattr(item, "filename", None):
                    raw_files.append(item)  # type: ignore[arg-type]

        existing_ids_raw = [str(v).strip() for v in form.getlist("evidence_ids") if str(v).strip()]
        if not raw_files and not existing_ids_raw:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="At least one valid inspection image is required before submitting feedback.",
            )

        # Validate feedback fields FIRST before persisting uploaded image bytes
        temp_ids = existing_ids_raw or ["PENDING_UPLOAD"]
        try:
            payload = DeliveryAgentFeedbackCreate(
                inspection_status=str(form.get("inspection_status") or ""),  # type: ignore[arg-type]
                product_condition=str(form.get("product_condition") or ""),  # type: ignore[arg-type]
                packaging_condition=str(form.get("packaging_condition") or ""),  # type: ignore[arg-type]
                tampering_or_usage_flag=str(form.get("tampering_or_usage_flag") or "None"),  # type: ignore[arg-type]
                observations=str(form.get("observations") or ""),
                evidence_ids=temp_ids,
                remarks=str(form.get("remarks")) if form.get("remarks") is not None else None,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.errors())

        # Validate and store uploaded files (rollback cleanly if any step fails)
        for uf in raw_files:
            raw = await uf.read()
            try:
                ev_doc = _store_verified_inspection_image(
                    db,
                    claim=claim,
                    agent_user=current_user,
                    raw=raw,
                    orig_name=uf.filename or "inspection.png",
                )
                created_multipart_docs.append(ev_doc)
                evidence_ids_input.append(ev_doc["evidence_id"])
            except Exception:
                _cleanup_created_evidence(db, created_multipart_docs)
                raise
        evidence_ids_input.extend(existing_ids_raw)
    else:
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON request body.")
        try:
            payload = DeliveryAgentFeedbackCreate(**body)
        except ValidationError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.errors())
        evidence_ids_input = [str(eid).strip() for eid in payload.evidence_ids if str(eid).strip()]

    if not evidence_ids_input:
        _cleanup_created_evidence(db, created_multipart_docs)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one valid inspection image is required before submitting feedback.",
        )

    # Validate referenced evidence IDs belong to this claim, have real disk files, and pass integrity check
    clean_ev_ids: list[str] = []
    evidence_metadata: list[dict[str, Any]] = []
    seen_ev: set[str] = set()
    for eid in evidence_ids_input:
        if eid in seen_ev:
            continue
        seen_ev.add(eid)
        ev = db["evidence"].find_one({
            "evidence_id": eid,
            "claim_id": claim_id,
            "uploaded_by_user_code": agent_code,
            "uploaded_by_role": "Delivery Agent",
            "evidence_source": {"$ne": "customer_submitted_bulk_import"},
        })
        if not ev:
            _cleanup_created_evidence(db, created_multipart_docs)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Evidence '{eid}' must be an independent Delivery Agent inspection photo belonging to claim '{claim_id}' (customer-submitted evidence cannot substitute).",
            )
        storage_path = ev.get("storage_path")
        if not storage_path or not Path(storage_path).is_file():
            _cleanup_created_evidence(db, created_multipart_docs)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Inspection image file for '{eid}' is missing on storage.",
            )
        clean_ev_ids.append(eid)
        evidence_metadata.append({
            "evidence_id": eid,
            "filename": ev.get("filename"),
            "content_type": ev.get("content_type"),
            "file_size_bytes": ev.get("file_size_bytes"),
            "sha256": ev.get("sha256"),
            "storage_ref": f"/evidence/file/{eid}",
            "uploaded_by": ev.get("uploaded_by_user_code") or ev.get("uploaded_by"),
            "uploaded_at": ev.get("uploaded_at").isoformat() if isinstance(ev.get("uploaded_at"), datetime) else ev.get("uploaded_at"),
        })

    # Atomically claim the submission lock on return_claims to defeat concurrent duplicate requests
    now = datetime.now(timezone.utc)
    if reopened:
        lock_filter: dict[str, Any] = {
            "claim_id": claim_id,
            "assigned_delivery_agent_id": agent_code,
            "delivery_feedback_reopened": True,
            "delivery_feedback_locked": {"$ne": True},
        }
    else:
        lock_filter = {
            "claim_id": claim_id,
            "assigned_delivery_agent_id": agent_code,
            "delivery_feedback_locked": {"$ne": True},
        }

    locked_claim = db["return_claims"].find_one_and_update(
        lock_filter,
        {
            "$set": {
                "delivery_feedback_locked": True,
                "delivery_feedback_reopened": False,
                "updated_at": now,
            }
        },
        return_document=True,
    )
    if locked_claim is None:
        _cleanup_created_evidence(db, created_multipart_docs)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Feedback already submitted for this claim.",
        )

    fb_id = f"DFB-{uuid4().hex[:8].upper()}"
    next_version = 1
    previous_feedback_id = None
    reopened_reason = None

    if reopened and existing_active is not None:
        previous_feedback_id = existing_active.get("feedback_id")
        next_version = int(existing_active.get("version") or 1) + 1
        reopened_reason = claim.get("delivery_feedback_requested_note")
        db["delivery_feedback"].update_one(
            {"_id": existing_active["_id"]},
            {
                "$set": {
                    "is_active": False,
                    "superseded_by": fb_id,
                    "superseded_at": now,
                    "superseded_reason": reopened_reason or "Amended following Supervisor clarification request",
                }
            },
        )
    elif db["delivery_feedback"].count_documents({"claim_id": claim_id}) > 0:
        next_version = db["delivery_feedback"].count_documents({"claim_id": claim_id}) + 1

    fb_doc = {
        "feedback_id": fb_id,
        "claim_id": claim_id,
        "delivery_agent_id": agent_code,
        "delivery_agent_name": current_user["full_name"],
        "inspection_status": payload.inspection_status,
        "product_condition": payload.product_condition,
        "packaging_condition": payload.packaging_condition,
        "tampering_or_usage_flag": payload.tampering_or_usage_flag,
        "observations": payload.observations,
        "evidence_ids": clean_ev_ids,
        "evidence_metadata": evidence_metadata,
        "remarks": payload.remarks,
        "is_active": True,
        "version": next_version,
        "is_update": bool(reopened and previous_feedback_id),
        "previous_feedback_id": previous_feedback_id,
        "reopened_reason": reopened_reason,
        "submitted_at": now,
        "updated_at": now,
    }
    try:
        db["delivery_feedback"].insert_one(fb_doc)
    except DuplicateKeyError:
        # MongoDB partial unique index caught a duplicate active record
        _cleanup_created_evidence(db, created_multipart_docs)
        if reopened and existing_active is not None:
            db["delivery_feedback"].update_one(
                {"_id": existing_active["_id"]},
                {"$set": {"is_active": True}, "$unset": {"superseded_by": "", "superseded_at": ""}},
            )
            db["return_claims"].update_one(
                {"claim_id": claim_id},
                {"$set": {"delivery_feedback_locked": False, "delivery_feedback_reopened": True}},
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Feedback already submitted for this claim.",
        )

    forwarded = bool(claim.get("forwarded_to_supervisor", False))
    cur_status = str(claim.get("status") or "DELIVERY_AGENT_ASSIGNED")
    next_status = cur_status
    sup_review_status = str(claim.get("supervisor_review_status") or "pending")
    if forwarded and cur_status not in ("ADDITIONAL_INVESTIGATION_REQUIRED", "ACCEPTED", "REJECTED"):
        validate_status_transition(cur_status, "READY_FOR_SUPERVISOR_REVIEW")
        next_status = "READY_FOR_SUPERVISOR_REVIEW"
        sup_review_status = "ready"

    db["return_claims"].update_one(
        {"claim_id": claim_id},
        {
            "$set": {
                "delivery_feedback_status": "submitted",
                "delivery_feedback_locked": True,
                "delivery_feedback_reopened": False,
                "latest_feedback_id": fb_id,
                "delivery_feedback_submitted_at": now,
                "supervisor_review_status": sup_review_status,
                "status": next_status,
                "updated_at": now,
            }
        },
    )
    if next_status != cur_status:
        record_workflow_status_change(
            db,
            claim_id=claim_id,
            from_status=cur_status,
            to_status=next_status,
            actor=current_user,
            reason="Delivery Agent submitted verified operational inspection feedback.",
            is_synthetic=bool(claim.get("is_synthetic", False)),
        )

    if next_status == "READY_FOR_SUPERVISOR_REVIEW":
        try:
            db["notifications"].insert_one({
                "notification_id": f"NTF-{uuid4().hex[:6].upper()}",
                "idempotency_key": f"ready_sup:{claim_id}:{fb_id}",
                "title": f"Ready for Supervisor Review · {claim_id}",
                "message": "Both AI investigation and Delivery Agent operational feedback (with photo evidence) are now available.",
                "severity": "medium",
                "claim_id": claim_id,
                "read": False,
                "created_at": now,
            })
        except DuplicateKeyError:
            pass

    record_audit_event(
        db,
        actor_id=agent_code,
        actor_email=current_user["email"],
        event_type="DELIVERY_AGENT_FEEDBACK_AMENDED" if fb_doc["is_update"] else "DELIVERY_AGENT_FEEDBACK_SUBMITTED",
        record_ref=claim_id,
        details={
            "feedback_id": fb_id,
            "version": next_version,
            "previous_feedback_id": previous_feedback_id,
            "inspection_status": payload.inspection_status,
            "product_condition": payload.product_condition,
            "packaging_condition": payload.packaging_condition,
            "tampering_or_usage_flag": payload.tampering_or_usage_flag,
            "evidence_ids": clean_ev_ids,
            "next_claim_status": next_status,
        },
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    publish_workflow_event(
        "delivery_feedback_submitted",
        claim_id,
        claim_status=next_status,
        assigned_delivery_agent_id=agent_code,
        extra={"feedback_id": fb_id, "delivery_feedback_status": "submitted"},
    )
    return {
        "feedback": serialize_doc(fb_doc),
        "claim": _sanitize_claim_for_delivery_agent(db, db["return_claims"].find_one({"claim_id": claim_id}), agent_code),  # type: ignore[arg-type]
    }


@router.post("/claims/{claim_id}/evidence", status_code=status.HTTP_201_CREATED)
async def upload_delivery_inspection_evidence(
    claim_id: str,
    note: str = Form(default=""),
    file: UploadFile = File(...),
    current_user: dict = Depends(require_delivery_agent_only),
    db: Database = Depends(get_database),
):
    agent_code = current_user["user_code"]
    claim = _get_assigned_claim_or_403(db, claim_id, agent_code)

    if claim.get("status") in TERMINAL_DECISION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Claim '{claim_id}' is finalized ({claim.get('status')}).",
        )
    if bool(claim.get("delivery_feedback_locked", False)) and not bool(claim.get("delivery_feedback_reopened", False)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Feedback already submitted for this claim. New uploads require Supervisor reopening.",
        )

    raw = await file.read()
    doc = _store_verified_inspection_image(
        db,
        claim=claim,
        agent_user=current_user,
        raw=raw,
        orig_name=file.filename or "inspection.png",
        note=note or "Delivery inspection photo",
    )
    return serialize_doc({
        "evidence_id": doc["evidence_id"],
        "claim_id": claim_id,
        "filename": doc["filename"],
        "content_type": doc["content_type"],
        "verified_format": doc["verified_format"],
        "file_size_bytes": doc["file_size_bytes"],
        "uploaded_at": doc["uploaded_at"],
    })


@router.delete("/claims/{claim_id}/evidence/{evidence_id}")
def delete_staged_delivery_evidence(
    claim_id: str,
    evidence_id: str,
    current_user: dict = Depends(require_delivery_agent_only),
    db: Database = Depends(get_database),
):
    """Allow Delivery Agent to remove or replace a staged inspection photo prior to feedback submission."""
    agent_code = current_user["user_code"]
    claim = _get_assigned_claim_or_403(db, claim_id, agent_code)
    if bool(claim.get("delivery_feedback_locked", False)) and not bool(claim.get("delivery_feedback_reopened", False)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete evidence after feedback submission.",
        )
    ev = db["evidence"].find_one({"evidence_id": evidence_id, "claim_id": claim_id, "uploaded_by_user_code": agent_code})
    if not ev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staged evidence not found.")
    linked = db["delivery_feedback"].find_one({"claim_id": claim_id, "evidence_ids": evidence_id})
    if linked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Evidence is already attached to submitted feedback and cannot be deleted.",
        )
    _cleanup_created_evidence(db, [ev])
    return {"deleted": True, "evidence_id": evidence_id}
