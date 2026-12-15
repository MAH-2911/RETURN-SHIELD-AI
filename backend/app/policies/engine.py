from datetime import datetime, timezone
from typing import Any


def evaluate_policy_rules(
    *,
    policy: dict[str, Any],
    claim: dict[str, Any],
    order: dict[str, Any] | None,
    product: dict[str, Any] | None,
    behavioral_metrics: dict[str, Any],
    composite_score: float,
    risk_category: str,
    evidence_count: int,
    flagged_links_count: int,
) -> dict[str, Any]:
    thresholds = policy.get("thresholds", {})
    category_rules = policy.get("category_rules", [])

    category = (product or {}).get("category", "Consumer Electronics")
    cat_rule = next((r for r in category_rules if r.get("category") == category), None)

    return_window = int((cat_rule or {}).get("return_window_days") or (product or {}).get("return_window_days") or thresholds.get("default_return_window_days", 10))
    high_value_trigger = float(thresholds.get("high_value_claim_inr", 10000.0))
    count_90d_trigger = int(thresholds.get("return_count_90d_trigger", 4))
    require_photo_above = float((cat_rule or {}).get("require_photo_above_inr", 2500.0))
    require_serial_above = float((cat_rule or {}).get("require_serial_check_above_inr", 15000.0))

    triggered_rules: list[dict[str, str]] = []
    recommendations: list[str] = []

    refund_amt = float(claim.get("refund_amount_inr", 0.0))

    # 1. Return window check
    within_window = True
    days_since_delivery: float | None = None
    if order and order.get("delivered_at") and claim.get("created_at"):
        d_at = order["delivered_at"]
        c_at = claim["created_at"]
        if isinstance(d_at, str):
            d_at = datetime.fromisoformat(d_at.replace("Z", "+00:00"))
        if isinstance(c_at, str):
            c_at = datetime.fromisoformat(c_at.replace("Z", "+00:00"))
        if d_at.tzinfo is None:
            d_at = d_at.replace(tzinfo=timezone.utc)
        if c_at.tzinfo is None:
            c_at = c_at.replace(tzinfo=timezone.utc)
        days_since_delivery = round(max(0.0, (c_at - d_at).total_seconds() / 86400.0), 1)
        if days_since_delivery > return_window:
            within_window = False
            triggered_rules.append({
                "rule_code": "POL-WINDOW-01",
                "severity": "High",
                "message": f"Claim filed {days_since_delivery} days post-delivery, exceeding {return_window}-day category window.",
            })
            recommendations.append("Verify exception approval before processing late return.")

    # 2. High-value & evidence checks
    if refund_amt >= high_value_trigger:
        triggered_rules.append({
            "rule_code": "POL-VALUE-02",
            "severity": "Medium",
            "message": f"Refund value ₹{refund_amt:,.0f} meets/exceeds high-value threshold (₹{high_value_trigger:,.0f}).",
        })
        recommendations.append("Hold instant refund until physical warehouse inspection.")

    if refund_amt >= require_photo_above and evidence_count == 0:
        triggered_rules.append({
            "rule_code": "POL-EVID-03",
            "severity": "Medium",
            "message": f"Photo evidence required for {category} claims >= ₹{require_photo_above:,.0f}; 0 attachments found.",
        })
        recommendations.append("Request photographic evidence from customer before proceeding.")

    if refund_amt >= require_serial_above:
        triggered_rules.append({
            "rule_code": "POL-SERIAL-04",
            "severity": "High",
            "message": f"Serial-plate verification required for claims >= ₹{require_serial_above:,.0f}.",
        })
        recommendations.append("Request clear close-up of serial/IMEI plate before refund release.")

    # 3. Frequency trigger
    claims_90d = int(behavioral_metrics.get("claims_90d", 0))
    if claims_90d >= count_90d_trigger:
        triggered_rules.append({
            "rule_code": "POL-FREQ-05",
            "severity": "High",
            "message": f"Customer filed {claims_90d} claims in 90 days (trigger threshold: {count_90d_trigger}).",
        })
        recommendations.append("Route to manual analyst queue for return-velocity review.")

    # 4. Critical / Supervisor Escalation
    if risk_category == "Critical" or flagged_links_count >= 2:
        triggered_rules.append({
            "rule_code": "POL-ESC-06",
            "severity": "Critical",
            "message": "Critical risk classification or multi-account flagged links require Investigation Supervisor sign-off.",
        })
        recommendations.append("Escalate case to Investigation Supervisor for final decision.")

    if not recommendations:
        recommendations.append("Claim eligible for standard analyst verification; no blocking policy violations triggered.")

    return {
        "policy_version": policy.get("version", "POL-v4.2"),
        "eligible_for_auto_refund": len(triggered_rules) == 0 and composite_score < 30,
        "within_return_window": within_window,
        "days_since_delivery": days_since_delivery,
        "return_window_days": return_window,
        "triggered_rules": triggered_rules,
        "recommendations": recommendations,
        "recommended_action": (
            "Escalate to Supervisor" if risk_category == "Critical"
            else "Request Additional Evidence" if (evidence_count == 0 and refund_amt >= require_photo_above) or risk_category == "High"
            else "Mark for Further Investigation" if risk_category == "Medium"
            else "Eligible for Legitimate Approval"
        ),
    }
