from datetime import datetime, timezone
import platform
import sys
from fastapi import APIRouter, Depends
from pymongo.database import Database
from app.agents.orchestrator import get_active_policy
from app.api.deps import get_current_user, require_admin
from app.audit.logger import record_audit_event
from app.core.config import get_effective_jwt_secret, get_settings, resolve_runtime_config
from app.cv.evidence import get_tesseract_version, is_tesseract_available, resolve_tesseract_cmd
from app.database.mongodb import get_database, mongo_manager, serialize_doc
from app.schemas.domain import SystemSettingsUpdate
from app.services.email_service import _normalize_smtp_password

router = APIRouter(prefix="/system", tags=["System & Health"])


@router.get("/health")
def system_health(db: Database = Depends(get_database)):
    ok, latency_ms, err = mongo_manager.ping()
    settings = get_settings()
    _, jwt_fallback = get_effective_jwt_secret(settings)
    runtime = resolve_runtime_config(db if ok else None)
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
            "isolation_forest_available": runtime["enable_isolation_forest"],
            "ocr_enabled": runtime["enable_ocr"],
            "networkx_graph_available": True,
            "llm_provider": runtime["llm_provider"],
            "llm_model": runtime["llm_model"],
            "llm_configured": runtime["llm_api_key_configured"],
            "gemini_api_key_configured": runtime["gemini_api_key_configured"],
            "smtp_configured": runtime["smtp_configured"],
            "smtp_host": runtime["smtp_host"],
            "smtp_port": runtime["smtp_port"],
            "smtp_use_tls": runtime["smtp_use_tls"],
            "smtp_password_configured": bool((settings.SMTP_PASSWORD or "").strip()),
            "smtp_password_normalized_length": len(_normalize_smtp_password(settings.SMTP_HOST, settings.SMTP_PASSWORD)),
            "smtp_sender_matches_username": (settings.SMTP_USERNAME or "").strip().lower() == (settings.SMTP_FROM_EMAIL or "").strip().lower(),
            "smtp_env_file_sources": [str(p) for p in (settings.model_config.get("env_file") or [])],
            "jwt_secret_configured": not jwt_fallback,
            "jwt_using_dev_fallback": jwt_fallback,
        },
    }


@router.get("/settings")
def get_system_settings(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    ok, latency_ms, err = mongo_manager.ping()
    settings = get_settings()
    runtime = resolve_runtime_config(db if ok else None)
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
            "policies", "analyst_decisions", "audit_logs", "email_deliveries",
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
            "llm_provider": runtime["llm_provider"],
            "llm_model": runtime["llm_model"],
            "llm_configured": runtime["llm_api_key_configured"],
            "gemini_api_key_configured": runtime["gemini_api_key_configured"],
            "smtp_configured": runtime["smtp_configured"],
            "smtp_host": runtime["smtp_host"],
            "smtp_port": runtime["smtp_port"],
            "smtp_use_tls": runtime["smtp_use_tls"],
            "smtp_password_configured": bool((settings.SMTP_PASSWORD or "").strip()),
            "smtp_password_normalized_length": len(_normalize_smtp_password(settings.SMTP_HOST, settings.SMTP_PASSWORD)),
            "smtp_sender_matches_username": (settings.SMTP_USERNAME or "").strip().lower() == (settings.SMTP_FROM_EMAIL or "").strip().lower(),
            "smtp_env_file_sources": [str(p) for p in (settings.model_config.get("env_file") or [])],
            "deterministic_fallback": True,
            "tesseract_ocr_available": is_tesseract_available(),
            "tesseract_version": get_tesseract_version(),
            "enable_ocr": runtime["enable_ocr"],
            "enable_isolation_forest": runtime["enable_isolation_forest"],
            "rate_limit_rpm": runtime["rate_limit_rpm"],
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

    runtime_updates: dict = {}
    if payload.llm_provider is not None:
        runtime_updates["llm_provider"] = payload.llm_provider
    if payload.llm_model is not None and payload.llm_model.strip():
        runtime_updates["llm_model"] = payload.llm_model.strip()
    if payload.rate_limit_rpm is not None:
        runtime_updates["rate_limit_rpm"] = payload.rate_limit_rpm
    if payload.enable_ocr is not None:
        runtime_updates["enable_ocr"] = payload.enable_ocr
    if payload.enable_isolation_forest is not None:
        runtime_updates["enable_isolation_forest"] = payload.enable_isolation_forest

    if runtime_updates:
        runtime_updates["updated_at"] = datetime.now(timezone.utc)
        runtime_updates["updated_by"] = current_user["email"]
        db["system_config"].update_one(
            {"config_id": "runtime"},
            {"$set": {"config_id": "runtime", **runtime_updates}},
            upsert=True,
        )

    runtime = resolve_runtime_config(db)
    audit_payload = {k: v for k, v in payload.model_dump().items() if v is not None}
    record_audit_event(
        db,
        actor_id=current_user["user_code"],
        actor_email=current_user["email"],
        event_type="SYSTEM_SETTINGS_UPDATED",
        record_ref="SYSTEM-CONFIG",
        details=audit_payload,
    )
    return {"status": "updated", "thresholds": thresholds, "runtime": runtime}
