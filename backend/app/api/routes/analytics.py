from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Query
from pymongo.database import Database
from app.api.deps import require_investigator_or_admin
from app.database.mongodb import get_database, serialize_doc
from app.ml.behavioral import get_behavioral_cohort_overview

router = APIRouter(prefix="/analytics", tags=["Analytics & Risk Intelligence"])


@router.get("/dashboard")
def get_dashboard_metrics(
    window_days: int = Query(default=30, ge=1, le=365),
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=window_days)

    claims = list(db["return_claims"].find())
    total_claims = len(claims)
    awaiting_statuses = {
        "NEW",
        "DELIVERY_AGENT_ASSIGNED",
        "INVESTIGATION_IN_PROGRESS",
        "INVESTIGATION_COMPLETED",
        "FORWARDED_TO_SUPERVISOR",
        "AWAITING_DELIVERY_AGENT_FEEDBACK",
        "READY_FOR_SUPERVISOR_REVIEW",
        "ADDITIONAL_INVESTIGATION_REQUIRED",
        "Queued for Agent Scoring",
        "In Investigation",
        "Pending Analyst Review",
        "Awaiting Evidence",
        "Escalated to Supervisor",
    }
    awaiting_count = sum(1 for c in claims if c.get("status") in awaiting_statuses)
    completed_count = total_claims - awaiting_count

    low_count = sum(1 for c in claims if c.get("risk_category") == "Low")
    medium_count = sum(1 for c in claims if c.get("risk_category") == "Medium")
    high_count = sum(1 for c in claims if c.get("risk_category") == "High")
    critical_count = sum(1 for c in claims if c.get("risk_category") == "Critical")
    suspicious_count = high_count + critical_count

    # Time series by day over last 14 days
    day_buckets: dict[str, dict] = {}
    for i in range(13, -1, -1):
        d = (now - timedelta(days=i)).strftime("%d %b")
        day_buckets[d] = {"date": d, "total": 0, "flagged": 0}

    for c in claims:
        dt = c.get("created_at")
        if isinstance(dt, datetime):
            key = dt.strftime("%d %b")
            if key in day_buckets:
                day_buckets[key]["total"] += 1
                if (c.get("risk_score") or 0) >= 60:
                    day_buckets[key]["flagged"] += 1

    # Category refund totals
    cat_totals: dict[str, float] = {}
    products_by_sku = {p["sku"]: p for p in db["products"].find()}
    for c in claims:
        sku = c.get("product_sku")
        cat = (products_by_sku.get(sku) or {}).get("category", "Consumer Electronics")
        cat_totals[cat] = cat_totals.get(cat, 0.0) + float(c.get("refund_amount_inr", 0.0))

    # Reason typology breakdown
    typology: dict[str, int] = {}
    for c in claims:
        rc = c.get("return_reason_category", "Other")
        typology[rc] = typology.get(rc, 0) + 1

    # Outcome breakdown
    outcomes = {
        "ACCEPTED": sum(1 for c in claims if c.get("status") in ("ACCEPTED", "Approved Legitimate")),
        "REJECTED": sum(1 for c in claims if c.get("status") in ("REJECTED", "Confirmed Fraud")),
        "READY_FOR_SUPERVISOR_REVIEW": sum(1 for c in claims if c.get("status") == "READY_FOR_SUPERVISOR_REVIEW"),
        "AWAITING_DELIVERY_AGENT_FEEDBACK": sum(1 for c in claims if c.get("status") == "AWAITING_DELIVERY_AGENT_FEEDBACK"),
        "INVESTIGATION_COMPLETED": sum(1 for c in claims if c.get("status") in ("INVESTIGATION_COMPLETED", "Pending Analyst Review")),
        "ADDITIONAL_INVESTIGATION_REQUIRED": sum(1 for c in claims if c.get("status") == "ADDITIONAL_INVESTIGATION_REQUIRED"),
    }

    recent_suspicious = list(
        db["return_claims"]
        .find({"risk_score": {"$gte": 30}})
        .sort([("risk_score", -1), ("created_at", -1)])
        .limit(6)
    )
    recent_audit = list(db["audit_logs"].find().sort("sequence", -1).limit(5))

    return serialize_doc({
        "window_days": window_days,
        "since": since.isoformat(),
        "kpis": {
            "total_claims": total_claims,
            "awaiting_investigation": awaiting_count,
            "suspicious_claims": suspicious_count,
            "high_risk_claims": high_count,
            "critical_risk_claims": critical_count,
            "investigations_completed": completed_count,
        },
        "risk_distribution": {
            "Low": low_count,
            "Medium": medium_count,
            "High": high_count,
            "Critical": critical_count,
        },
        "claims_over_time": list(day_buckets.values()),
        "category_trends_inr": [
            {"category": k, "total_inr": round(v, 2)}
            for k, v in sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)
        ],
        "typology_distribution": [
            {"typology": k, "count": v, "pct": round((v / max(1, total_claims)) * 100.0, 1)}
            for k, v in sorted(typology.items(), key=lambda x: x[1], reverse=True)
        ],
        "outcomes": outcomes,
        "recent_suspicious_claims": recent_suspicious,
        "recent_activity": recent_audit,
        "is_synthetic_dataset": any(c.get("is_synthetic") for c in claims),
    })


@router.get("/behavioral")
def get_behavioral_analytics(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    return get_behavioral_cohort_overview(db, limit=limit)


@router.get("/risk-intelligence")
def get_risk_intelligence_overview(
    claim_id: str | None = Query(default=None),
    current_user: dict = Depends(require_investigator_or_admin),
    db: Database = Depends(get_database),
):
    if claim_id:
        assessment = db["risk_assessments"].find_one({"claim_id": claim_id}, sort=[("calculated_at", -1)])
    else:
        assessment = db["risk_assessments"].find_one(sort=[("composite_score", -1), ("calculated_at", -1)])

    history = list(db["risk_assessments"].find().sort("calculated_at", -1).limit(20))
    active_model = db["model_metadata"].find_one({"is_active": True})
    confirmed_decisions = db["analyst_decisions"].count_documents(
        {"ground_truth_label": {"$in": ["Confirmed Fraud", "Legitimate Return"]}}
    )

    return serialize_doc({
        "featured_assessment": assessment,
        "risk_history": history,
        "model_metadata": active_model,
        "confirmed_post_review_labels": confirmed_decisions,
        "calibrated_probability_available": False,
        "calibrated_probability_disclaimer": (
            "Heuristic weighted risk scores are displayed only. Calibrated fraud probability is withheld "
            "until a sufficient production ground-truth dataset is reconciled."
        ),
    })
