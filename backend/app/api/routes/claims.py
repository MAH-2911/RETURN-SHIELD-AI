from datetime import datetime, timezone
import random
import re
from uuid import uuid4
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import (
    require_admin,
    require_analyst_only,
    require_investigator_or_admin,
    require_supervisor_or_admin,
)
from app.api.routes.events import publish_workflow_event
from app.audit.logger import record_audit_event
from app.core.security import resolve_access_status
from app.core.workflow import (
    TERMINAL_DECISION_STATUSES,
    assign_delivery_agent_atomically,
    is_delivery_agent_eligible,
    record_assignment_history,
    record_workflow_status_change,
    select_random_eligible_delivery_agent,
    validate_status_transition,
)
from app.database.mongodb import get_database, serialize_doc
from app.schemas.bulk_import import BulkImportConfirmRequest
from app.schemas.domain import (
    AdminReassignDeliveryAgentRequest,
    AnalystNoteCreate,
    ForwardToSupervisorRequest,
    ReturnClaimCreate,
    ReturnClaimUpdate,
)
from app.services.bulk_import_service import (
    dispatch_bulk_assignment_notifications_bg,
    execute_bulk_import,
    generate_bulk_import_template,
    generate_bulk_zip_template,
    generate_error_report_xlsx,
    get_preview_staged_image_path,
    list_bulk_import_history,
    preview_bulk_excel_import,
)
from app.services.claim_creation_service import create_and_assign_claim_record
from app.services.email_service import (
    dispatch_assignment_notification,
    dispatch_assignment_notification_bg,
    dispatch_delivery_agent_report_bg,
)
from app.services.report_service import (
    build_investigation_report,
    generate_delivery_agent_pdf,
    generate_report_pdf,
    persist_investigation_report,
)

router = APIRouter(prefix="/claims", tags=["Return Claims"])


@router.get("/delivery-agents")
def list_delivery_agents(
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_database),
):
    docs = list(db["users"].find({"role": "Delivery Agent"}, {"password_hash": 0, "token_version": 0}).sort("full_name", ASCENDING))
    items = []
    for d in docs:
        items.append({
            "user_code": d.get("user_code"),
            "full_name": d.get("full_name"),
            "email": d.get("email"),
            "email_verified": bool(d.get("email_verified") is True),
            "is_active": bool(d.get("is_active", False)),
            "access_status": resolve_access_status(d),
            "eligible": is_delivery_agent_eligible(d),
        })
    return {"items": items}


@router.get("")
def list_claims(
    search: str | None = Query(default=None),
    risk_category: str | None = Query(default=None),
    claim_status: str | None = Query(default=None, alias="status"),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    query: dict = {}
    if search:
        rx = {"$regex": re.escape(search.strip()), "$options": "i"}
        query["$or"] = [
            {"claim_id": rx},
            {"customer_id": rx},
            {"order_id": rx},
            {"product_name": rx},
            {"return_reason_category": rx},
        ]
    if risk_category and risk_category.lower() != "all":
        query["risk_category"] = risk_category
    if claim_status and claim_status.lower() != "all":
        query["status"] = claim_status

    allowed_sorts = {"created_at", "risk_score", "refund_amount_inr", "claim_id"}
    sort_field = sort_by if sort_by in allowed_sorts else "created_at"
    direction = DESCENDING if sort_dir.lower() == "desc" else ASCENDING

    total = db["return_claims"].count_documents(query)
    skip = (page - 1) * page_size
    docs = list(
        db["return_claims"]
        .find(query)
        .sort(sort_field, direction)
        .skip(skip)
        .limit(page_size)
    )
    dlv_map = {
        u["user_code"]: {
            "full_name": u.get("full_name"),
            "eligible": is_delivery_agent_eligible(u),
        }
        for u in db["users"].find({"role": "Delivery Agent"}, {"user_code": 1, "role": 1, "full_name": 1, "email": 1, "email_verified": 1, "is_active": 1, "access_status": 1})
    }
    page_cids = [d["claim_id"] for d in docs if "claim_id" in d]
    ev_counts: dict[str, int] = {}
    cust_ev_counts: dict[str, int] = {}
    if page_cids:
        for ev in db["evidence"].find(
            {"claim_id": {"$in": page_cids}},
            {"claim_id": 1, "evidence_category": 1, "evidence_source": 1},
        ):
            ecid = str(ev.get("claim_id") or "")
            ev_counts[ecid] = ev_counts.get(ecid, 0) + 1
            if (
                ev.get("evidence_category") == "customer_submitted_evidence"
                or ev.get("evidence_source") == "customer_submitted_bulk_import"
            ):
                cust_ev_counts[ecid] = cust_ev_counts.get(ecid, 0) + 1

    enriched = []
    for d in docs:
        s = serialize_doc(d) or {}
        aid = s.get("assigned_delivery_agent_id")
        if aid and aid in dlv_map:
            s["delivery_agent_name"] = dlv_map[aid]["full_name"]
            s["delivery_agent_eligible"] = dlv_map[aid]["eligible"]
        else:
            s["delivery_agent_name"] = None
            s["delivery_agent_eligible"] = False
        cid_key = str(s.get("claim_id") or "")
        s["evidence_count"] = ev_counts.get(cid_key, 0)
        s["customer_evidence_count"] = cust_ev_counts.get(cid_key, 0)
        enriched.append(s)

    return {
        "items": enriched,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_claim(
    payload: ReturnClaimCreate,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(require_analyst_only),
    db: Database = Depends(get_database),
):
    return create_and_assign_claim_record(
        db,
        customer_id=payload.customer_id,
        order_id=payload.order_id,
        product_sku=payload.product_sku,
        return_reason_category=payload.return_reason_category,
        return_reason_text=payload.return_reason_text,
        refund_amount_inr=payload.refund_amount_inr,
        courier_inbound_weight_grams=payload.courier_inbound_weight_grams,
        return_request_date=payload.return_request_date,
        external_request_id=payload.external_request_id,
        assigned_analyst=payload.assigned_analyst,
        actor=current_user,
        claim_id=payload.claim_id,
        is_synthetic=payload.is_synthetic,
        creation_source="manual",
        schedule_background_email=lambda cid, snap: background_tasks.add_task(
            dispatch_assignment_notification_bg, cid, snap
        ),
    )


@router.get("/bulk-import/template")
def download_bulk_import_template(
    current_user: dict = Depends(require_analyst_only),
):
    content = generate_bulk_import_template()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="Return_Shield_AI_Claims_Template.xlsx"'},
    )


@router.get("/bulk-import/zip-template")
def download_bulk_import_zip_template(
    current_user: dict = Depends(require_analyst_only),
):
    content = generate_bulk_zip_template()
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="return_claims_import_template.zip"'},
    )


@router.get("/bulk-import/preview/{preview_id}/image/{image_key}")
def get_bulk_import_preview_image(
    preview_id: str,
    image_key: str,
    current_user: dict = Depends(require_analyst_only),
    db: Database = Depends(get_database),
):
    fpath, mime = get_preview_staged_image_path(
        db,
        preview_id=preview_id,
        image_key=image_key,
        actor=current_user,
    )
    return FileResponse(fpath, media_type=mime, filename=fpath.name)


@router.post("/bulk-import/preview")
async def preview_bulk_claims_upload(
    file: UploadFile = File(...),
    current_user: dict = Depends(require_analyst_only),
    db: Database = Depends(get_database),
):
    raw = await file.read()
    return preview_bulk_excel_import(
        db,
        filename=(file.filename or "claims_upload.xlsx"),
        raw=raw,
        actor=current_user,
    )


@router.get("/bulk-import/preview/{preview_id}/error-report")
def download_bulk_import_error_report(
    preview_id: str,
    current_user: dict = Depends(require_analyst_only),
    db: Database = Depends(get_database),
):
    content = generate_error_report_xlsx(db, preview_id=preview_id, actor=current_user)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="Bulk_Import_Errors_{preview_id}.xlsx"'},
    )


@router.post("/bulk-import/confirm", status_code=status.HTTP_201_CREATED)
def confirm_bulk_claims_import(
    payload: BulkImportConfirmRequest,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(require_analyst_only),
    db: Database = Depends(get_database),
):
    return execute_bulk_import(
        db,
        preview_id=payload.preview_id,
        idempotency_key=payload.idempotency_key,
        actor=current_user,
        schedule_batch_emails=lambda imp_id, cids, snap: background_tasks.add_task(
            dispatch_bulk_assignment_notifications_bg, imp_id, cids, snap
        ),
    )


@router.get("/bulk-import/history")
def get_bulk_import_history(
    limit: int = Query(default=30, ge=1, le=100),
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    return {"items": list_bulk_import_history(db, actor=current_user, limit=limit)}


@router.post("/bulk-import/{import_id}/retry-emails")
def retry_bulk_import_emails(
    import_id: str,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_database),
):
    imp = db["claim_imports"].find_one({"import_id": import_id})
    if not imp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import record not found.")
    claim_ids = list(imp.get("imported_claim_ids") or [])
    if not claim_ids:
        return {"queued": 0, "import_id": import_id}
    pending_or_failed = [
        c["claim_id"]
        for c in db["return_claims"].find(
            {
                "claim_id": {"$in": claim_ids},
                "assigned_delivery_agent_id": {"$ne": None},
                "assignment_email_status": {"$in": ["pending", "failed"]},
            },
            {"claim_id": 1},
        )
    ]
    actor_snap = {"user_code": current_user["user_code"], "email": current_user["email"]}
    if pending_or_failed:
        background_tasks.add_task(dispatch_bulk_assignment_notifications_bg, import_id, pending_or_failed, actor_snap)
    return {"queued": len(pending_or_failed), "import_id": import_id}


@router.get("/{claim_id}")
def get_claim_detail(
    claim_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    customer = db["customers"].find_one({"customer_id": claim["customer_id"]})
    order = db["orders"].find_one({"order_id": claim["order_id"]})
    product = db["products"].find_one({"sku": (order or {}).get("sku")}) if order else None

    cust_orders_count = db["orders"].count_documents({"customer_id": claim["customer_id"]})
    prior_claims = list(
        db["return_claims"]
        .find({"customer_id": claim["customer_id"], "claim_id": {"$ne": claim_id}})
        .sort("created_at", -1)
    )
    lifetime_refunds = sum(float(c.get("refund_amount_inr", 0.0)) for c in prior_claims)
    evidence_items = list(db["evidence"].find({"claim_id": claim_id}).sort("uploaded_at", -1))
    investigation = db["investigations"].find_one({"claim_id": claim_id}, sort=[("completed_at", -1)])
    agent_executions = []
    if investigation:
        agent_executions = list(
            db["agent_executions"].find({"investigation_id": investigation["investigation_id"]})
        )
    risk_assessment = db["risk_assessments"].find_one({"claim_id": claim_id}, sort=[("calculated_at", -1)])
    decisions = list(db["supervisor_decisions"].find({"claim_id": claim_id}).sort("decided_at", -1))
    if not decisions:
        decisions = list(db["analyst_decisions"].find({"claim_id": claim_id}).sort("decided_at", -1))

    dlv_id = claim.get("assigned_delivery_agent_id")
    delivery_agent = (
        db["users"].find_one({"user_code": dlv_id}, {"password_hash": 0, "token_version": 0})
        if dlv_id
        else None
    )
    assignment_history = list(db["assignment_history"].find({"claim_id": claim_id}).sort("assigned_at", DESCENDING))
    delivery_feedback = list(
        db["delivery_feedback"].find({"claim_id": claim_id}).sort([("is_active", DESCENDING), ("version", DESCENDING), ("submitted_at", DESCENDING)])
    )
    latest_report = db["reports"].find_one({"claim_id": claim_id}, sort=[("generated_at", DESCENDING)])
    email_history = list(db["email_deliveries"].find({"claim_id": claim_id}).sort("created_at", DESCENDING).limit(10))

    return serialize_doc({
        "claim": claim,
        "delivery_agent": {
            **(delivery_agent or {}),
            "eligible": is_delivery_agent_eligible(delivery_agent),
        } if delivery_agent else None,
        "assignment_history": assignment_history,
        "delivery_feedback": delivery_feedback,
        "latest_report": latest_report,
        "email_deliveries": email_history,
        "customer": customer,
        "customer_stats": {
            "total_orders": cust_orders_count,
            "prior_returns": len(prior_claims),
            "return_rate_pct": round((len(prior_claims) + 1) / max(1, cust_orders_count) * 100.0, 1),
            "lifetime_refunds_inr": round(lifetime_refunds, 2),
        },
        "prior_claims": prior_claims[:5],
        "order": order,
        "product": product,
        "evidence": evidence_items,
        "investigation": investigation,
        "agent_executions": agent_executions,
        "risk_assessment": risk_assessment,
        "decisions": decisions,
    })


@router.patch("/{claim_id}")
def update_claim(
    claim_id: str,
    payload: ReturnClaimUpdate,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    if claim.get("status") in TERMINAL_DECISION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Finalized claim ({claim.get('status')}) cannot be modified.",
        )

    raw_dump = payload.model_dump(exclude_unset=True)
    updates = {k: v for k, v in raw_dump.items() if v is not None and k != "investigation_note"}
    now = datetime.now(timezone.utc)
    if updates:
        updates["updated_at"] = now
        db["return_claims"].update_one({"claim_id": claim_id}, {"$set": updates})
        record_audit_event(
            db,
            actor_id=current_user["user_code"],
            actor_email=current_user["email"],
            event_type="CLAIM_UPDATED",
            record_ref=claim_id,
            details={k: v for k, v in updates.items() if k != "updated_at"},
            is_synthetic=bool(claim.get("is_synthetic", False)),
        )

    if payload.investigation_note:
        note_entry = {
            "note_id": f"NOTE-{uuid4().hex[:6].upper()}",
            "author_id": current_user["user_code"],
            "author_name": current_user["full_name"],
            "author_email": current_user["email"],
            "author_role": current_user["role"],
            "note": payload.investigation_note,
            "created_at": now.isoformat(),
        }
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {"$push": {"investigation_notes": note_entry}, "$set": {"updated_at": now}},
        )
        record_audit_event(
            db,
            actor_id=current_user["user_code"],
            actor_email=current_user["email"],
            event_type="INVESTIGATION_NOTE_ADDED",
            record_ref=claim_id,
            details={"note_id": note_entry["note_id"]},
            is_synthetic=bool(claim.get("is_synthetic", False)),
        )

    return serialize_doc(db["return_claims"].find_one({"claim_id": claim_id}))


@router.post("/{claim_id}/notes", status_code=status.HTTP_201_CREATED)
def add_investigation_note(
    claim_id: str,
    payload: AnalystNoteCreate,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    now = datetime.now(timezone.utc)
    note_entry = {
        "note_id": f"NOTE-{uuid4().hex[:6].upper()}",
        "author_id": current_user["user_code"],
        "author_name": current_user["full_name"],
        "author_email": current_user["email"],
        "author_role": current_user["role"],
        "note": payload.note,
        "created_at": now.isoformat(),
    }
    db["return_claims"].update_one(
        {"claim_id": claim_id},
        {"$push": {"investigation_notes": note_entry}, "$set": {"updated_at": now}},
    )
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="INVESTIGATION_NOTE_ADDED",
        record_ref=claim_id,
        details={"note_id": note_entry["note_id"], "note": payload.note},
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )
    return {"note": note_entry, "claim": serialize_doc(db["return_claims"].find_one({"claim_id": claim_id}))}


@router.post("/{claim_id}/forward-to-supervisor")
def forward_investigation_to_supervisor(
    claim_id: str,
    background_tasks: BackgroundTasks,
    payload: ForwardToSupervisorRequest | None = None,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    if claim.get("status") in TERMINAL_DECISION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Claim is already finalized ({claim.get('status')}).",
        )
    if not claim.get("latest_investigation_id") or claim.get("investigation_status") not in ("completed", "forwarded"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Run and complete the 7-agent investigation before forwarding to Supervisor.",
        )

    now = datetime.now(timezone.utc)
    if payload and payload.notes and payload.notes.strip():
        note_entry = {
            "note_id": f"NOTE-{uuid4().hex[:6].upper()}",
            "author_id": current_user["user_code"],
            "author_name": current_user["full_name"],
            "author_email": current_user["email"],
            "author_role": current_user["role"],
            "note": payload.notes.strip(),
            "created_at": now.isoformat(),
        }
        db["return_claims"].update_one({"claim_id": claim_id}, {"$push": {"investigation_notes": note_entry}})

    fb_submitted = claim.get("delivery_feedback_status") == "submitted" and (
        db["delivery_feedback"].count_documents({"claim_id": claim_id, "is_active": True}) > 0
        or db["delivery_feedback"].count_documents({"claim_id": claim_id}) > 0
    )
    cur_status = str(claim.get("status") or "INVESTIGATION_COMPLETED")
    next_status = "READY_FOR_SUPERVISOR_REVIEW" if fb_submitted else "AWAITING_DELIVERY_AGENT_FEEDBACK"
    validate_status_transition(cur_status, next_status)
    sup_review_status = "ready" if fb_submitted else "awaiting_feedback"
    has_dlv_agent = bool(str(claim.get("assigned_delivery_agent_id") or "").strip())

    # Update claim state to forwarded first, then build, validate, and persist report PDF in MongoDB
    db["return_claims"].update_one(
        {"claim_id": claim_id},
        {
            "$set": {
                "status": next_status,
                "investigation_status": "forwarded",
                "forwarded_to_supervisor": True,
                "forwarded_at": now,
                "forwarded_by": current_user["email"],
                "forwarded_by_id": current_user["user_code"],
                "supervisor_review_status": sup_review_status,
                "report_email_status": "pending" if has_dlv_agent else "recipient_not_assigned",
                "updated_at": now,
            }
        },
    )

    report = build_investigation_report(db, claim_id)
    internal_pdf = generate_report_pdf(report)
    if not internal_pdf or not internal_pdf.startswith(b"%PDF"):
        # Revert forwarding state if PDF report generation failed unexpectedly
        db["return_claims"].update_one(
            {"claim_id": claim_id},
            {
                "$set": {
                    "status": cur_status,
                    "investigation_status": claim.get("investigation_status", "completed"),
                    "forwarded_to_supervisor": bool(claim.get("forwarded_to_supervisor", False)),
                    "supervisor_review_status": claim.get("supervisor_review_status", "pending"),
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Investigation report PDF generation failed; forwarding aborted safely.",
        )

    persisted_report = persist_investigation_report(
        db,
        claim_id=claim_id,
        report=report,
        pdf_bytes=internal_pdf,
        actor=current_user,
        forwarded=True,
    )
    # Pre-validate delivery-safe PDF when a Delivery Agent is assigned
    if has_dlv_agent:
        dlv_doc = db["users"].find_one({"user_code": claim.get("assigned_delivery_agent_id")})
        if dlv_doc:
            dlv_pdf = generate_delivery_agent_pdf(report, dlv_doc)
            if not dlv_pdf or not dlv_pdf.startswith(b"%PDF"):
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Delivery-safe PDF generation failed.",
                )

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="REPORT_GENERATED",
        record_ref=claim_id,
        details={
            "report_id": persisted_report["report_id"],
            "report_version": persisted_report["report_version"],
            "bytes": persisted_report["pdf_size_bytes"],
            "trigger": "forwarding_to_supervisor",
        },
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )

    if cur_status != "FORWARDED_TO_SUPERVISOR":
        record_workflow_status_change(
            db,
            claim_id=claim_id,
            from_status=cur_status,
            to_status="FORWARDED_TO_SUPERVISOR",
            actor=current_user,
            reason="Analyst forwarded completed 7-agent investigation to Supervisor.",
            is_synthetic=bool(claim.get("is_synthetic", False)),
        )
    record_workflow_status_change(
        db,
        claim_id=claim_id,
        from_status="FORWARDED_TO_SUPERVISOR",
        to_status=next_status,
        actor=current_user,
        reason="Derived post-forwarding review readiness state.",
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )

    try:
        db["notifications"].insert_one({
            "notification_id": f"NTF-{uuid4().hex[:6].upper()}",
            "idempotency_key": f"fwd:{claim_id}:{persisted_report['report_version']}",
            "title": f"Investigation Forwarded · {claim_id}",
            "message": f"Forwarded by {current_user['full_name']}. Status: {next_status}.",
            "severity": "medium",
            "claim_id": claim_id,
            "read": False,
            "created_at": now,
        })
    except DuplicateKeyError:
        pass

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="INVESTIGATION_FORWARDED_TO_SUPERVISOR",
        record_ref=claim_id,
        details={
            "investigation_id": claim.get("latest_investigation_id"),
            "report_version": persisted_report["report_version"],
            "next_status": next_status,
            "delivery_feedback_ready": fb_submitted,
        },
        is_synthetic=bool(claim.get("is_synthetic", False)),
    )

    # Automatically dispatch delivery-safe PDF report via background task (idempotent & non-blocking)
    actor_snap = {"user_code": current_user["user_code"], "email": current_user["email"]}
    background_tasks.add_task(dispatch_delivery_agent_report_bg, claim_id, report, actor_snap)

    publish_workflow_event(
        "claim_forwarded",
        claim_id,
        claim_status=next_status,
        assigned_delivery_agent_id=claim.get("assigned_delivery_agent_id"),
        extra={"report_version": persisted_report["report_version"]},
    )
    return serialize_doc(db["return_claims"].find_one({"claim_id": claim_id}))


@router.post("/{claim_id}/retry-assignment-notification")
def retry_assignment_notification(
    claim_id: str,
    current_user: dict = Depends(require_supervisor_or_admin),
    db: Database = Depends(get_database),
):
    """Safely retry sending the initial assignment email notification for Supervisor or Admin."""
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return claim not found.")
    delivery = dispatch_assignment_notification(
        db,
        claim_id=claim_id,
        actor=current_user,
        trigger_mode="manual_retry",
        force_resend=True,
    )
    return {"delivery": delivery}


@router.post("/{claim_id}/assign-delivery-agent")
def admin_safe_assign_delivery_agent(
    claim_id: str,
    payload: AdminReassignDeliveryAgentRequest,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_database),
):
    claim = db["return_claims"].find_one({"claim_id": claim_id})
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return claim not found.")
    if claim.get("status") in TERMINAL_DECISION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot reassign Delivery Agent on a finalized claim.",
        )

    cur_id = (claim.get("assigned_delivery_agent_id") or "").strip() or None
    cur_agent = db["users"].find_one({"user_code": cur_id}) if cur_id else None
    cur_is_eligible = bool(cur_id and is_delivery_agent_eligible(cur_agent))
    if cur_is_eligible and not payload.force_reassign:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Assigned Delivery Agent account is active and eligible; reassignment requires force_reassign=true or an unassigned/ineligible agent.",
        )

    if payload.delivery_agent_id:
        candidate = db["users"].find_one({"user_code": payload.delivery_agent_id.strip()})
        if not is_delivery_agent_eligible(candidate):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target Delivery Agent is ineligible (must be active, allowed, and email verified).",
            )
        if cur_id and candidate and candidate.get("user_code") == cur_id and payload.force_reassign:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target Delivery Agent is already assigned to this claim.",
            )
    else:
        eligible_list = [
            u for u in db["users"].find({"role": "Delivery Agent"})
            if is_delivery_agent_eligible(u) and (not cur_id or u.get("user_code") != cur_id)
        ]
        if eligible_list:
            import secrets
            candidate = secrets.choice(eligible_list)
        else:
            candidate = select_random_eligible_delivery_agent(db)
        if not candidate or (cur_id and payload.force_reassign and candidate.get("user_code") == cur_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No alternative eligible active verified Delivery Agent account exists.",
            )

    assign_method = (
        "admin_manual_reassignment"
        if cur_is_eligible and payload.force_reassign
        else ("admin_ineligible_recovery" if cur_id else "admin_pending_assignment")
    )
    updated = assign_delivery_agent_atomically(
        db,
        claim_id=claim_id,
        agent_doc=candidate,
        actor=current_user,
        method=assign_method,
        reason=payload.reason,
        require_unassigned=(cur_id is None),
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent assignment already assigned this claim.",
        )

    actor_snap = {"user_code": current_user["user_code"], "email": current_user["email"]}
    background_tasks.add_task(dispatch_assignment_notification_bg, claim_id, actor_snap)
    if updated.get("forwarded_to_supervisor"):
        rpt = build_investigation_report(db, claim_id)
        background_tasks.add_task(dispatch_delivery_agent_report_bg, claim_id, rpt, actor_snap)

    publish_workflow_event(
        "claim_assigned",
        claim_id,
        claim_status=updated.get("status"),
        assigned_delivery_agent_id=updated.get("assigned_delivery_agent_id"),
    )
    return serialize_doc(updated)
