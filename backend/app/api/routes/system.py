import platform
import sys
from fastapi import APIRouter, Depends
from pymongo.database import Database
from app.agents.orchestrator import get_active_policy
from app.api.deps import get_current_user, require_admin
from app.audit.logger import record_audit_event
from app.core.config import get_settings
from app.cv.evidence import get_tesseract_version, is_tesseract_available, resolve_tesseract_cmd
from app.database.mongodb import get_database, mongo_manager, serialize_doc
from app.schemas.domain import SystemSettingsUpdate

router = APIRouter(prefix="/system", tags=["System & Health"])


@router.get("/health")
def system_health(db: Database = Depends(get_database)):
    ok, latency_ms, err = mongo_manager.ping()
    settings = get_settings()
    return {
        "status": "healthy" if ok else "degraded",
        "app_name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
        "database": {
            "engine": "MongoDB",
            "connected": ok,
            "latency_ms": latency_ms,
            "db_name": mongo_manager.db_name,
            "error": err,
        },
        "capabilities": {
            "tesseract_ocr_available": is_tesseract_available(),
            "tesseract_version": get_tesseract_version(),
            "tesseract_cmd": resolve_tesseract_cmd(),
            "isolation_forest_available": True,
            "networkx_graph_available": True,
            "llm_provider": settings.LLM_PROVIDER,
            "llm_configured": bool(settings.LLM_API_KEY),
        },
    }


@router.get("/settings")
def get_system_settings(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    ok, latency_ms, err = mongo_manager.ping()
    settings = get_settings()
    models = list(db["model_metadata"].find().sort("evaluated_at", -1))
    policy = get_active_policy(db)
    recent_failed_jobs = list(
        db["agent_executions"]
        .find({"status": "failed"})
        .sort("executed_at", -1)
        .limit(10)
    )
    collection_counts = {
        name: db[name].count_documents({})
        for name in [
            "users", "customers", "orders", "products", "return_claims",
            "evidence", "investigations", "agent_executions", "risk_assessments",
            "policies", "analyst_decisions", "audit_logs",
        ]
    }

    return serialize_doc({
        "application": {
            "name": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "environment": settings.APP_ENV,
            "api_prefix": settings.API_V1_PREFIX,
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
        },
        "database": {
            "engine": "MongoDB (Primary Persistent Store)",
            "connected": ok,
            "latency_ms": latency_ms,
            "database_name": mongo_manager.db_name,
            "error": err,
            "collection_counts": collection_counts,
        },
        "agents_and_models": {
            "llm_provider": settings.LLM_PROVIDER,
            "llm_configured": bool(settings.LLM_API_KEY),
            "deterministic_fallback": True,
            "tesseract_ocr_available": is_tesseract_available(),
            "tesseract_version": get_tesseract_version(),
            "active_thresholds": policy.get("thresholds", {}),
            "active_weights": policy.get("weights", {}),
        },
        "models": models,
        "recent_failed_jobs": recent_failed_jobs,
    })


@router.patch("/settings")
def update_system_settings(
    payload: SystemSettingsUpdate,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_database),
):
    policy = get_active_policy(db)
    thresholds = dict(policy.get("thresholds", {}))
    if payload.high_risk_min is not None:
        thresholds["high_risk_min"] = payload.high_risk_min
    if payload.critical_risk_min is not None:
        thresholds["critical_risk_min"] = payload.critical_risk_min

    db["policies"].update_one(
        {"version": policy["version"]},
        {"$set": {"thresholds": thresholds}},
    )

    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="SYSTEM_SETTINGS_UPDATED",
        record_ref="SYSTEM-CONFIG",
        details=payload.model_dump(),
    )
    return {"status": "updated", "thresholds": thresholds}
