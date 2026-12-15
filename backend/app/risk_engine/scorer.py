from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from app.schemas.investigation import RiskAssessmentOut, RiskFactorBreakdown


def evaluate_risk(
    *,
    claim_id: str,
    investigation_id: str,
    policy: dict[str, Any],
    claim_factor: dict[str, Any],
    graph_factor: dict[str, Any],
    visual_factor: dict[str, Any],
    behavioral_factor: dict[str, Any],
    velocity_factor: dict[str, Any],
    counter_evidence: list[str] | None = None,
) -> RiskAssessmentOut:
    weights = policy.get("weights", {})
    thresholds = policy.get("thresholds", {})

    w_beh = int(weights.get("behavioral_anomalies", 25))
    w_grp = int(weights.get("graph_relationship_risk", 25))
    w_vis = int(weights.get("visual_evidence_mismatch", 25))
    w_vel = int(weights.get("return_frequency_velocity", 15))
    w_clm = int(weights.get("claim_order_inconsistency", 10))

    factor_specs = [
        ("behavioral_anomalies", "Behavioral anomalies", w_beh, behavioral_factor),
        ("graph_relationship_risk", "Graph relationship risk", w_grp, graph_factor),
        ("visual_evidence_mismatch", "Visual evidence mismatch", w_vis, visual_factor),
        ("return_frequency_velocity", "Return frequency and velocity", w_vel, velocity_factor),
        ("claim_order_inconsistency", "Claim and order inconsistencies", w_clm, claim_factor),
    ]

    total_weight = sum(w for _, _, w, _ in factor_specs) or 100
    breakdowns: list[RiskFactorBreakdown] = []
    missing_evidence: list[str] = []
    present_weight = 0
    total_score = 0.0
    significant_count = 0

    for key, label, weight_pct, data in factor_specs:
        is_missing = bool(data.get("is_missing", False))
        # Missing data MUST NOT increase risk and MUST NOT renormalize remaining weights upward.
        raw_score = 0.0 if is_missing else max(0.0, min(100.0, float(data.get("raw_score", 0.0))))
        weighted_contrib = round((raw_score * weight_pct) / 100.0, 2)
        if not is_missing:
            present_weight += weight_pct
            total_score += weighted_contrib
        else:
            missing_note = data.get("missing_reason") or f"{label} data unavailable (scored neutrally at 0)."
            missing_evidence.append(missing_note)

        for extra_miss in data.get("extra_missing_notes", []):
            missing_evidence.append(extra_miss)

        is_significant = (not is_missing) and (raw_score >= 55.0)
        if is_significant:
            significant_count += 1

        breakdowns.append(
            RiskFactorBreakdown(
                factor_key=key,
                factor_name=label,
                weight_percent=weight_pct,
                raw_factor_score=round(raw_score, 1),
                weighted_contribution=weighted_contrib,
                is_missing=is_missing,
                is_significant=is_significant,
                evidence_summary=str(data.get("summary", "No notable anomalies observed.")),
                evidence_refs=list(data.get("evidence_refs", [])),
            )
        )

    composite_score = round(max(0.0, min(100.0, total_score)), 1)
    data_completeness = round((present_weight / total_weight) * 100.0, 1)

    med_min = int(thresholds.get("medium_risk_min", 30))
    high_min = int(thresholds.get("high_risk_min", 60))
    crit_min = int(thresholds.get("critical_risk_min", 80))

    verified_hard_override = bool(claim_factor.get("verified_hard_evidence_override", False))

    if composite_score >= crit_min:
        if significant_count >= 2 or verified_hard_override:
            risk_category = "Critical"
            if verified_hard_override and significant_count < 2:
                critical_rule_applied = "Critical assigned via documented hard-evidence override (verified courier weight & manifest mismatch)."
            else:
                critical_rule_applied = f"Critical assigned: score >= {crit_min} with {significant_count} independent significant factors."
        else:
            risk_category = "High"
            critical_rule_applied = (
                f"Capped at High despite score {composite_score} >= {crit_min}: requires at least 2 independent significant factors or verified hard-evidence override."
            )
    elif composite_score >= high_min:
        risk_category = "High"
        critical_rule_applied = f"High risk band ({high_min}–{crit_min - 1}); analyst review required."
    elif composite_score >= med_min:
        risk_category = "Medium"
        critical_rule_applied = f"Medium risk band ({med_min}–{high_min - 1}); standard monitoring."
    else:
        risk_category = "Low"
        critical_rule_applied = f"Low risk band (0–{med_min - 1}); no significant multi-factor elevation."

    # Confidence reflects signal agreement and completeness, independent from score magnitude
    agreement_bonus = 0.12 if significant_count >= 2 or (composite_score < 30 and present_weight >= 75) else 0.0
    confidence = round(min(0.96, max(0.35, 0.45 + 0.40 * (data_completeness / 100.0) + agreement_bonus)), 2)

    return RiskAssessmentOut(
        assessment_id=f"RSK-{uuid4().hex[:8].upper()}",
        claim_id=claim_id,
        investigation_id=investigation_id,
        composite_score=composite_score,
        risk_category=risk_category,
        confidence=confidence,
        data_completeness=data_completeness,
        critical_rule_applied=critical_rule_applied,
        factors=breakdowns,
        missing_evidence=missing_evidence,
        counter_evidence=counter_evidence or [],
        calibrated_probability_available=False,
        calculated_at=datetime.now(timezone.utc),
    )
