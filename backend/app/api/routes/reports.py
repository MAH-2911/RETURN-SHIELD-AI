from fastapi import APIRouter, Depends, HTTPException, Response, status
from pymongo.database import Database
from app.api.deps import get_current_user
from app.audit.logger import record_audit_event
from app.database.mongodb import get_database
from app.services.report_service import build_investigation_report, generate_report_pdf

router = APIRouter(prefix="/reports", tags=["Investigation Reports"])


@router.get("/{claim_id}")
def get_report(
    claim_id: str,
    current_user: dict = Depends(get_current_user),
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
    return report


@router.get("/{claim_id}/pdf")
def download_report_pdf(
    claim_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    try:
        report = build_investigation_report(db, claim_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    pdf_bytes = generate_report_pdf(report)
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
        headers={"Content-Disposition": f'attachment; filename="{report["report_id"]}.pdf"'},
    )
