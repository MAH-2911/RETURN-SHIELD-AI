import re
from fastapi import APIRouter, Depends, Query
from pymongo.database import Database
from app.api.deps import require_investigator_or_admin
from app.audit.logger import verify_audit_chain
from app.database.mongodb import get_database, serialize_doc

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


@router.get("")
def list_audit_logs(
    event_type: str | None = Query(default=None),
    record_ref: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    query: dict = {}
    if event_type and event_type.lower() != "all":
        query["event_type"] = event_type
    if record_ref:
        query["record_ref"] = {"$regex": re.escape(record_ref.strip()), "$options": "i"}

    total = db["audit_logs"].count_documents(query)
    skip = (page - 1) * page_size
    docs = list(db["audit_logs"].find(query).sort("sequence", -1).skip(skip).limit(page_size))
    chain_status = verify_audit_chain(db)

    return {
        "items": [serialize_doc(d) for d in docs],
        "total": total,
        "page": page,
        "page_size": page_size,
        "chain_verification": chain_status,
    }


@router.get("/verify")
def verify_chain(
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    return verify_audit_chain(db)
