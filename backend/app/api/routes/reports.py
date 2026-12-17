from fastapi import APIRouter, Depends, HTTPException, Response, status
from pymongo.database import Database
from app.api.deps import require_investigator_or_admin, require_supervisor_or_admin
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database
from app.services.email_service import (
    dispatch_assignment_notification,
    dispatch_delivery_agent_report,
    get_email_delivery_summary,
)
from app.services.report_service import build_investigation_report, generate_report_pdf, persist_investigation_report

router = APIRouter(prefix="/reports", tags=["Investigation Reports"])


@router.get("/{claim_id}")
def get_report(
    claim_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    try:
        report = build_investigation_report(db, claim_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="REPORT_VIEWED",
        record_ref=claim_id,
        details={"report_id": report["report_id"]},
    )
    can_view_recipient = current_user.get("role") in ("admin", "System Administrator", "Investigation Supervisor")
    report["email_delivery"] = get_email_delivery_summary(
        db,
        claim_id=claim_id,
        report=report,
        include_recipient_email=can_view_recipient,
    )
    return report


@router.post("/{claim_id}/generate")
def generate_internal_investigation_report(
    claim_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    """Generates internal investigation report for Supervisor review. Analysts cannot email Delivery Agents."""
    try:
        report = build_investigation_report(db, claim_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    pdf_bytes = generate_report_pdf(report)
    if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="PDF report generation failed.")

    persisted = persist_investigation_report(
        db,
        claim_id=claim_id,
        report=report,
        pdf_bytes=pdf_bytes,
        actor=current_user,
        forwarded=bool((report.get("claim") or {}).get("forwarded_to_supervisor", False)),
    )
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="REPORT_GENERATED",
        record_ref=claim_id,
        details={
            "report_id": report["report_id"],
            "report_version": persisted["report_version"],
            "bytes": len(pdf_bytes),
        },
    )
    can_view_recipient = current_user.get("role") in ("admin", "System Administrator", "Investigation Supervisor")
    report["email_delivery"] = get_email_delivery_summary(
        db,
        claim_id=claim_id,
        report=report,
        include_recipient_email=can_view_recipient,
    )
    return report


@router.post("/{claim_id}/resend-email")
def resend_delivery_agent_email(
    claim_id: str,
    current_user: dict = Depends(require_supervisor_or_admin),
    db: Database = Depends(get_database),
):
    """Strictly restricted to Investigation Supervisor or Admin; Analysts and Delivery Agents are rejected (403)."""
    try:
        report = build_investigation_report(db, claim_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    pdf_bytes = generate_report_pdf(report)
    if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="PDF report generation failed.")

    delivery = dispatch_delivery_agent_report(
        db,
        claim_id=claim_id,
        report=report,
        actor=current_user,
        trigger_mode="manual_resend",
        force_resend=True,
    )
    summary = get_email_delivery_summary(
        db,
        claim_id=claim_id,
        report=report,
        include_recipient_email=True,
    )
    return {"delivery": delivery, "email_delivery": summary}


@router.get("/{claim_id}/pdf")
def download_report_pdf(
    claim_id: str,
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    """Exports internal investigator PDF dossier without triggering Delivery Agent emails."""
    try:
        report = build_investigation_report(db, claim_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    pdf_bytes = generate_report_pdf(report)
    if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="PDF report generation failed.")

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="REPORT_PDF_EXPORTED",
        record_ref=claim_id,
        details={"report_id": report["report_id"], "bytes": len(pdf_bytes)},
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{report["report_id"]}.pdf"',
        },
    )
