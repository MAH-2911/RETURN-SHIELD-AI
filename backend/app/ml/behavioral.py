from datetime import datetime, timedelta, timezone
from typing import Any
import numpy as np
from pymongo.database import Database
from sklearn.ensemble import IsolationForest


def compute_customer_behavioral_metrics(
    db: Database,
    customer_id: str,
    category: str = "Consumer Electronics",
    min_orders_baseline: int = 3,
    high_value_inr: float = 10000.0,
) -> dict[str, Any]:
    customer = db["customers"].find_one({"customer_id": customer_id}) or {}
    orders = list(db["orders"].find({"customer_id": customer_id}))
    claims = list(db["return_claims"].find({"customer_id": customer_id}))

    total_orders = len(orders)
    total_claims = len(claims)
    now = datetime.now(timezone.utc)
    cutoff_90d = now - timedelta(days=90)

    def _as_utc(dt: Any) -> datetime | None:
        if isinstance(dt, datetime):
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        if isinstance(dt, str):
            try:
                parsed = datetime.fromisoformat(dt.replace("Z", "+00:00"))
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            except ValueError:
                return None
        return None

    claims_90d = 0
    latencies: list[float] = []
    high_value_claims = 0
    lifetime_refund = 0.0
    order_map = {o["order_id"]: o for o in orders if "order_id" in o}

    for clm in claims:
        c_dt = _as_utc(clm.get("created_at"))
        if c_dt and c_dt >= cutoff_90d:
            claims_90d += 1
        amt = float(clm.get("refund_amount_inr", 0.0))
        if clm.get("status") in ("Approved Legitimate", "Pending Analyst Review", "In Investigation", "Awaiting Evidence", "Escalated to Supervisor", "Confirmed Fraud"):
            lifetime_refund += amt
        if amt >= high_value_inr:
            high_value_claims += 1
        ord_doc = order_map.get(clm.get("order_id", ""))
        if ord_doc:
            d_dt = _as_utc(ord_doc.get("delivered_at") or ord_doc.get("ordered_at"))
            if c_dt and d_dt:
                diff_days = max(0.0, (c_dt - d_dt).total_seconds() / 86400.0)
                latencies.append(diff_days)

    return_to_order_ratio = round(total_claims / total_orders, 3) if total_orders > 0 else 0.0
    avg_latency_days = round(float(np.mean(latencies)), 2) if latencies else None
    high_value_skew = round(high_value_claims / total_claims, 2) if total_claims > 0 else 0.0
    insufficient_history = total_orders < min_orders_baseline

    # Category baselines
    category_baselines = {
        "Consumer Electronics": 0.062,
        "Smartwatches & Audio": 0.075,
        "Footwear & Apparel": 0.145,
        "Home Appliances": 0.058,
    }
    baseline_rate = category_baselines.get(category, 0.08)

    return {
        "customer_id": customer_id,
        "customer_name": customer.get("full_name", "Unknown Customer"),
        "total_orders": total_orders,
        "total_claims": total_claims,
        "claims_90d": claims_90d,
        "return_to_order_ratio": return_to_order_ratio,
        "lifetime_refund_inr": round(lifetime_refund, 2),
        "avg_latency_days": avg_latency_days,
        "high_value_skew": high_value_skew,
        "category": category,
        "category_baseline_rate": baseline_rate,
        "insufficient_history": insufficient_history,
        "min_orders_baseline": min_orders_baseline,
    }


def run_isolation_forest_scoring(
    db: Database,
    target_customer_id: str,
    category: str = "Consumer Electronics",
    min_orders_baseline: int = 3,
    high_value_inr: float = 10000.0,
    use_isolation_forest: bool = True,
) -> dict[str, Any]:
    all_customers = list(db["customers"].find({}, {"customer_id": 1, "full_name": 1}))
    metrics_list: list[dict[str, Any]] = []
    feature_rows: list[list[float]] = []

    target_metrics: dict[str, Any] | None = None
    for c in all_customers:
        cid = c["customer_id"]
        m = compute_customer_behavioral_metrics(
            db,
            cid,
            category=category,
            min_orders_baseline=min_orders_baseline,
            high_value_inr=high_value_inr,
        )
        if cid == target_customer_id:
            target_metrics = m
        if not m["insufficient_history"]:
            metrics_list.append(m)
            feature_rows.append([
                m["return_to_order_ratio"],
                float(m["claims_90d"]),
                float(m["avg_latency_days"] if m["avg_latency_days"] is not None else 6.0),
                m["high_value_skew"],
                float(np.log1p(m["lifetime_refund_inr"])),
            ])

    if target_metrics is None:
        target_metrics = compute_customer_behavioral_metrics(
            db,
            target_customer_id,
            category=category,
            min_orders_baseline=min_orders_baseline,
            high_value_inr=high_value_inr,
        )

    if target_metrics["insufficient_history"]:
        return {
            **target_metrics,
            "model": "IsolationForest(scikit-learn)",
            "model_executed": False,
            "anomaly_label": "insufficient_history",
            "anomaly_raw_score": 0.0,
            "behavioral_factor_score": 0.0,
            "velocity_factor_score": 0.0,
            "note": (
                f"Customer has {target_metrics['total_orders']} order(s) (< {min_orders_baseline} baseline minimum); "
                "marked as insufficient history and scored neutrally."
            ),
        }

    anomaly_score_norm = 0.0
    is_anomaly = False
    model_executed = False

    if use_isolation_forest and len(feature_rows) >= 6:
        X = np.array(feature_rows, dtype=float)
        clf = IsolationForest(
            n_estimators=100,
            contamination=0.15,
            random_state=42,
        )
        clf.fit(X)
        target_vec = np.array([[
            target_metrics["return_to_order_ratio"],
            float(target_metrics["claims_90d"]),
            float(target_metrics["avg_latency_days"] if target_metrics["avg_latency_days"] is not None else 6.0),
            target_metrics["high_value_skew"],
            float(np.log1p(target_metrics["lifetime_refund_inr"])),
        ]])
        pred = int(clf.predict(target_vec)[0])  # -1 anomaly, 1 normal
        decision = float(clf.decision_function(target_vec)[0])  # lower = more anomalous
        is_anomaly = pred == -1
        # Map decision function roughly [-0.25, +0.25] -> [100, 0]
        anomaly_score_norm = round(max(0.0, min(100.0, (0.16 - decision) * 260.0)), 1)
        model_executed = True
    else:
        # Deterministic fallback when dataset is very small
        ratio_excess = max(0.0, target_metrics["return_to_order_ratio"] - target_metrics["category_baseline_rate"])
        anomaly_score_norm = round(min(100.0, ratio_excess * 180.0 + target_metrics["high_value_skew"] * 25.0), 1)
        is_anomaly = anomaly_score_norm >= 55.0

    # Separate behavioral anomaly (pattern/skew/IsolationForest) from velocity (90d frequency + latency)
    skew_component = target_metrics["high_value_skew"] * 25.0
    ratio_gap = max(0.0, target_metrics["return_to_order_ratio"] - target_metrics["category_baseline_rate"])
    behavioral_factor_score = round(min(100.0, 0.70 * anomaly_score_norm + 0.30 * min(100.0, ratio_gap * 200.0 + skew_component)), 1)

    vel_count_score = min(65.0, target_metrics["claims_90d"] * 15.0)
    latency_val = target_metrics["avg_latency_days"]
    vel_latency_score = 25.0 if (latency_val is not None and latency_val <= 1.5) else 12.0 if (latency_val is not None and latency_val <= 3.5) else 0.0
    velocity_factor_score = round(min(100.0, vel_count_score + vel_latency_score), 1)

    return {
        **target_metrics,
        "model": "IsolationForest(scikit-learn)" if model_executed else "DeterministicBaselineFallback",
        "model_executed": model_executed,
        "is_anomaly": is_anomaly,
        "anomaly_label": "anomaly" if is_anomaly else "normal",
        "anomaly_raw_score": anomaly_score_norm,
        "behavioral_factor_score": behavioral_factor_score,
        "velocity_factor_score": velocity_factor_score,
        "note": "Behavioral analysis compares customer return skew and Isolation Forest outlier score against cohort baselines.",
    }


def get_behavioral_cohort_overview(db: Database, limit: int = 50) -> dict[str, Any]:
    customers = list(db["customers"].find().limit(limit))
    rows: list[dict[str, Any]] = []
    features: list[list[float]] = []
    valid_indices: list[int] = []

    for c in customers:
        m = compute_customer_behavioral_metrics(db, c["customer_id"])
        rows.append(m)
        if not m["insufficient_history"]:
            valid_indices.append(len(rows) - 1)
            features.append([
                m["return_to_order_ratio"],
                float(m["claims_90d"]),
                float(m["avg_latency_days"] if m["avg_latency_days"] is not None else 6.0),
                m["high_value_skew"],
                float(np.log1p(m["lifetime_refund_inr"])),
            ])

    if len(features) >= 6:
        X = np.array(features, dtype=float)
        clf = IsolationForest(n_estimators=100, contamination=0.15, random_state=42)
        preds = clf.fit_predict(X)
        scores = clf.decision_function(X)
        for pos, idx in enumerate(valid_indices):
            rows[idx]["is_anomaly"] = int(preds[pos]) == -1
            rows[idx]["anomaly_score"] = round(max(0.0, min(100.0, (0.16 - float(scores[pos])) * 260.0)), 1)
    else:
        for idx in valid_indices:
            r = rows[idx]
            sc = round(min(100.0, max(0.0, r["return_to_order_ratio"] - 0.08) * 200.0), 1)
            r["is_anomaly"] = sc >= 55.0
            r["anomaly_score"] = sc

    for r in rows:
        if r["insufficient_history"]:
            r["is_anomaly"] = False
            r["anomaly_score"] = None

    anomalies_count = sum(1 for r in rows if r.get("is_anomaly"))
    insufficient_count = sum(1 for r in rows if r.get("insufficient_history"))
    avg_ratio = round(float(np.mean([r["return_to_order_ratio"] for r in rows])) * 100.0, 2) if rows else 0.0

    return {
        "total_customers_analyzed": len(rows),
        "anomalies_detected": anomalies_count,
        "insufficient_history_count": insufficient_count,
        "cohort_avg_return_rate_pct": avg_ratio,
        "customers": rows,
    }
