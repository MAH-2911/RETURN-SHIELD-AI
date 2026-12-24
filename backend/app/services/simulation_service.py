from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4
from pymongo import DESCENDING, ReturnDocument
from pymongo.database import Database
from app.agents.ag07_explanation import ExplanationAgent, _normalize_gemini_model
from app.agents.orchestrator import get_active_policy, run_full_investigation
from app.audit.logger import record_audit_event
from app.core.config import get_settings, resolve_runtime_config
from app.policies.engine import evaluate_policy_rules
from app.risk_engine.scorer import evaluate_risk
from app.schemas.domain import (
    SimulationCreateRequest,
    SimulationRequest,
    SimulationUpdateRequest,
)


class SimulationConflictError(Exception):
    """Raised when a concurrent execution lock or running state blocks the requested operation."""


SCENARIO_PRESETS: dict[str, dict[str, Any]] = {
    "normal_customer": {
        "label": "Normal Customer",
        "reason_category": "Size / Fit Issue",
        "reason_text": "Ordered wrong size; returning unused item with original tags intact.",
        "default_amount": 3499.0,
        "default_sku": "SHOE-RUN9",
        "default_include_evidence": True,
        "claim_factor": {"raw_score": 5.0, "is_missing": False, "summary": "Order value and inbound weight match outbound manifest."},
        "graph_factor": {"raw_score": 0.0, "is_missing": False, "summary": "Unique device and IP; no linked flagged accounts."},
        "visual_factor": {"raw_score": 8.0, "is_missing": False, "summary": "92.4% pHash similarity against catalog SKU."},
        "behavioral_factor": {"raw_score": 6.0, "is_missing": False, "summary": "Return rate 7.1% (1 of 14 orders), within category baseline."},
        "velocity_factor": {"raw_score": 5.0, "is_missing": False, "summary": "1 claim in 90d · Mean latency 4.8d."},
        "claims_90d": 1,
        "flagged_links": 0,
        "counter": ["Verified primary UPI handle", "13 prior orders without dispute"],
    },
    "repeated_refund_claims": {
        "label": "Repeated Refund Claims",
        "reason_category": "Defective / Not Working",
        "reason_text": "Item stopped charging within two days of delivery; requesting full refund.",
        "default_amount": 14990.0,
        "default_sku": "SW-AMOLED",
        "default_include_evidence": True,
        "claim_factor": {"raw_score": 32.0, "is_missing": False, "summary": "Reason text 83% similar to customer's prior 3 claims."},
        "graph_factor": {"raw_score": 18.0, "is_missing": False, "summary": "Single device observed across 1 household IP."},
        "visual_factor": {"raw_score": 25.0, "is_missing": False, "summary": "76.2% pHash similarity; minor scuffing observed."},
        "behavioral_factor": {"raw_score": 78.0, "is_missing": False, "summary": "Isolation Forest outlier (return rate 46.2% vs 6.2% baseline)."},
        "velocity_factor": {"raw_score": 76.0, "is_missing": False, "summary": "5 refund claims in 90d · Mean latency 2.1d."},
        "claims_90d": 5,
        "flagged_links": 0,
        "counter": ["Verified UPI handle"],
    },
    "empty_box_allegation": {
        "label": "Empty-Box Allegation",
        "reason_category": "Empty Box Received",
        "reason_text": "Outer carton arrived sealed but internal product box was completely empty.",
        "default_amount": 64500.0,
        "default_sku": "CAM-4K88",
        "default_include_evidence": True,
        "claim_factor": {
            "raw_score": 85.0,
            "is_missing": False,
            "verified_hard_evidence_override": True,
            "summary": "Outbound courier manifest 1,180g vs customer return parcel 210g (82.2% discrepancy).",
        },
        "graph_factor": {"raw_score": 45.0, "is_missing": False, "summary": "Device shares subnet with 1 prior escalated account."},
        "visual_factor": {"raw_score": 68.0, "is_missing": False, "summary": "Submitted empty carton photo; pHash 51.0% vs studio product baseline (supporting signal only)."},
        "behavioral_factor": {"raw_score": 66.0, "is_missing": False, "summary": "High-value return skew (0.85) flagged by Isolation Forest."},
        "velocity_factor": {"raw_score": 52.0, "is_missing": False, "summary": "3 high-value claims in 90d."},
        "claims_90d": 3,
        "flagged_links": 1,
        "counter": [],
    },
    "product_swapping_indicators": {
        "label": "Product Swapping Indicators",
        "reason_category": "Wrong Item / Counterfeit",
        "reason_text": "Received older model with generic cable instead of ordered wireless headset.",
        "default_amount": 8299.0,
        "default_sku": "WH-400BLK",
        "default_include_evidence": True,
        "claim_factor": {"raw_score": 42.0, "is_missing": False, "summary": "Wrong-item narrative + 220g weight delta vs SKU spec."},
        "graph_factor": {"raw_score": 30.0, "is_missing": False, "summary": "Shared shipping PIN with 1 secondary account."},
        "visual_factor": {"raw_score": 82.0, "is_missing": False, "summary": "54.3% pHash similarity + non-OEM accessory geometry mismatch."},
        "behavioral_factor": {"raw_score": 64.0, "is_missing": False, "summary": "35.0% return rate vs 7.5% Audio baseline."},
        "velocity_factor": {"raw_score": 58.0, "is_missing": False, "summary": "4 claims in 90d · Latency 2.6d."},
        "claims_90d": 4,
        "flagged_links": 0,
        "counter": ["No prior confirmed fraud adjudications"],
    },
    "multiple_account_activity": {
        "label": "Multiple-Account Activity",
        "reason_category": "Damaged in Transit",
        "reason_text": "Product casing cracked during courier transit; requesting refund.",
        "default_amount": 18500.0,
        "default_sku": "KB-MECH01",
        "default_include_evidence": True,
        "claim_factor": {"raw_score": 25.0, "is_missing": False, "summary": "Courier inbound weight log pending (scored neutrally)."},
        "graph_factor": {"raw_score": 86.0, "is_missing": False, "summary": "4 customer accounts linked via shared device DEV-SYNTH-99 and shipping PIN 411038 (2 flagged)."},
        "visual_factor": {"raw_score": 45.0, "is_missing": False, "summary": "69.5% pHash similarity."},
        "behavioral_factor": {"raw_score": 62.0, "is_missing": False, "summary": "Coordinated cluster return rate 41%."},
        "velocity_factor": {"raw_score": 60.0, "is_missing": False, "summary": "4 cluster claims in 30d."},
        "claims_90d": 4,
        "flagged_links": 2,
        "counter": ["Household/shared-device possibility requires analyst verification"],
    },
    "suspicious_device_relationships": {
        "label": "Suspicious Device Relationships",
        "reason_category": "Missing Accessories",
        "reason_text": "Charging dock and warranty card missing from sealed retail pack.",
        "default_amount": 4999.0,
        "default_sku": "DOCK-USBC",
        "default_include_evidence": True,
        "claim_factor": {"raw_score": 20.0, "is_missing": False, "summary": "Claim filed 70h post-delivery."},
        "graph_factor": {"raw_score": 74.0, "is_missing": False, "summary": "Device fingerprint shared with 1 previously confirmed fraud account within 14 days."},
        "visual_factor": {"raw_score": 58.0, "is_missing": False, "summary": "61.4% pHash similarity vs catalog reference."},
        "behavioral_factor": {"raw_score": 58.0, "is_missing": False, "summary": "33.3% return rate across 12 orders."},
        "velocity_factor": {"raw_score": 45.0, "is_missing": False, "summary": "3 claims in 90d."},
        "claims_90d": 3,
        "flagged_links": 1,
        "counter": ["Shared device alone is not standalone proof of fraud"],
    },
    "high_return_frequency": {
        "label": "High Return Frequency",
        "reason_category": "Does Not Meet Expectations",
        "reason_text": "Performance below expectations after trial use.",
        "default_amount": 12499.0,
        "default_sku": "EB-PRO2",
        "default_include_evidence": False,
        "claim_factor": {"raw_score": 18.0, "is_missing": False, "summary": "Submitted within 9-day window; narrative concise."},
        "graph_factor": {"raw_score": 12.0, "is_missing": False, "summary": "No linked accounts detected."},
        "visual_factor": {"raw_score": 0.0, "is_missing": True, "missing_reason": "No photo evidence uploaded in simulation (scored neutrally at 0).", "summary": "No photo uploaded."},
        "behavioral_factor": {"raw_score": 84.0, "is_missing": False, "summary": "Isolation Forest anomaly: 62.5% return ratio (10 returns of 16 orders)."},
        "velocity_factor": {"raw_score": 92.0, "is_missing": False, "summary": "7 refund claims in 90d · Mean latency 1.8d."},
        "claims_90d": 7,
        "flagged_links": 0,
        "counter": ["No multi-account device sharing"],
    },
}


def _clean_text(value: str | None, field_name: str, min_len: int) -> str:
    cleaned = (value or "").strip()
    if len(cleaned) < min_len:
        raise ValueError(f"{field_name} must be at least {min_len} non-space characters.")
    return cleaned


def _resolve_config(
    db: Database,
    *,
    scenario_type: str,
    customer_name: str,
    product_sku: str | None,
    refund_amount_inr: float | None,
    include_evidence: bool,
    claims_90d_override: int | None,
    flagged_links_override: int | None,
    custom_notes: str | None,
) -> dict[str, Any]:
    if scenario_type not in SCENARIO_PRESETS:
        raise ValueError(f"Unsupported scenario_type '{scenario_type}'.")
    preset = SCENARIO_PRESETS[scenario_type]
    clean_customer = _clean_text(customer_name, "customer_name", 2)

    sku = (product_sku or "").strip() or None
    product_doc = None
    if sku:
        product_doc = db["products"].find_one({"sku": sku})
        if not product_doc:
            raise ValueError(f"Unknown product SKU '{sku}'. Select a valid SKU from the product catalog.")
    elif preset.get("default_sku"):
        product_doc = db["products"].find_one({"sku": preset["default_sku"]})
        if product_doc:
            sku = product_doc["sku"]

    effective_amount = float(refund_amount_inr) if refund_amount_inr is not None else float(preset["default_amount"])
    effective_claims_90d = int(claims_90d_override) if claims_90d_override is not None else int(preset["claims_90d"])
    effective_links = int(flagged_links_override) if flagged_links_override is not None else int(preset["flagged_links"])
    notes = (custom_notes or "").strip() or None

    return {
        "scenario_type": scenario_type,
        "scenario_label": preset["label"],
        "reason_category": preset["reason_category"],
        "reason_text": notes or preset["reason_text"],
        "customer_name": clean_customer,
        "product_sku": sku,
        "product_name": (product_doc or {}).get("name") or sku or "Simulated Catalog Product",
        "product_category": (product_doc or {}).get("category") or "Consumer Electronics",
        "return_window_days": int((product_doc or {}).get("return_window_days") or 10),
        "refund_amount_inr": round(effective_amount, 2),
        "include_evidence": bool(include_evidence),
        "claims_90d": effective_claims_90d,
        "flagged_links": effective_links,
        "custom_notes": notes,
    }


def _factor_impact_direction(factor: dict[str, Any]) -> str:
    if factor.get("is_missing"):
        return "insufficient_data"
    raw = float(factor.get("raw_factor_score", 0.0))
    if factor.get("is_significant") or raw >= 40.0:
        return "increased_risk"
    if raw <= 15.0:
        return "kept_risk_low"
    return "moderate_signal"


def _build_policy_conditions(
    *,
    policy: dict[str, Any],
    config: dict[str, Any],
    assessment_dict: dict[str, Any],
    policy_eval: dict[str, Any],
    evidence_count: int,
) -> list[dict[str, Any]]:
    thresholds = policy.get("thresholds", {})
    category_rules = policy.get("category_rules", [])
    category = config["product_category"]
    cat_rule = next((r for r in category_rules if r.get("category") == category), None)

    return_window = int((cat_rule or {}).get("return_window_days") or policy_eval.get("return_window_days", 10))
    high_value_trigger = float(thresholds.get("high_value_claim_inr", 10000.0))
    require_photo_above = float((cat_rule or {}).get("require_photo_above_inr", 2500.0))
    require_serial_above = float((cat_rule or {}).get("require_serial_check_above_inr", 15000.0))
    count_90d_trigger = int(thresholds.get("return_count_90d_trigger", 4))

    triggered_codes = {r.get("rule_code") for r in policy_eval.get("triggered_rules", [])}
    refund_amt = float(config["refund_amount_inr"])
    claims_90d = int(config["claims_90d"])
    flagged_links = int(config["flagged_links"])
    risk_category = assessment_dict.get("risk_category", "Low")

    return [
        {
            "rule_code": "POL-WINDOW-01",
            "condition": f"Category return window ({category}: {return_window} days)",
            "threshold_value": f"<= {return_window} days",
            "observed_value": "Within return window (no delivery timestamp delta exceeded)" if "POL-WINDOW-01" not in triggered_codes else "Window exceeded",
            "satisfied": "POL-WINDOW-01" in triggered_codes,
            "outcome": "Triggered exception requirement" if "POL-WINDOW-01" in triggered_codes else "Within allowed window",
        },
        {
            "rule_code": "POL-VALUE-02",
            "condition": "High-value claim hold threshold",
            "threshold_value": f">= INR {high_value_trigger:,.0f}",
            "observed_value": f"INR {refund_amt:,.0f}",
            "satisfied": "POL-VALUE-02" in triggered_codes,
            "outcome": "Hold instant refund until physical inspection" if "POL-VALUE-02" in triggered_codes else "Below high-value threshold",
        },
        {
            "rule_code": "POL-EVID-03",
            "condition": f"Photo evidence mandatory for {category}",
            "threshold_value": f"Refund >= INR {require_photo_above:,.0f} & evidence = 0",
            "observed_value": f"INR {refund_amt:,.0f} · {evidence_count} evidence attachment(s)",
            "satisfied": "POL-EVID-03" in triggered_codes,
            "outcome": "Additional photo evidence required" if "POL-EVID-03" in triggered_codes else "Requirement satisfied / not triggered",
        },
        {
            "rule_code": "POL-SERIAL-04",
            "condition": f"Serial/IMEI verification for {category}",
            "threshold_value": f">= INR {require_serial_above:,.0f}",
            "observed_value": f"INR {refund_amt:,.0f}",
            "satisfied": "POL-SERIAL-04" in triggered_codes,
            "outcome": "Close-up serial plate verification required" if "POL-SERIAL-04" in triggered_codes else "Not required below threshold",
        },
        {
            "rule_code": "POL-FREQ-05",
            "condition": "90-day customer claim velocity trigger",
            "threshold_value": f">= {count_90d_trigger} claims / 90d",
            "observed_value": f"{claims_90d} claims / 90d",
            "satisfied": "POL-FREQ-05" in triggered_codes,
            "outcome": "Route to manual velocity review" if "POL-FREQ-05" in triggered_codes else "Below velocity trigger",
        },
        {
            "rule_code": "POL-ESC-06",
            "condition": "Supervisor escalation trigger",
            "threshold_value": "Critical risk OR >= 2 flagged links",
            "observed_value": f"Band={risk_category} · Flagged links={flagged_links}",
            "satisfied": "POL-ESC-06" in triggered_codes,
            "outcome": "Escalation to Investigation Supervisor required" if "POL-ESC-06" in triggered_codes else "Not escalated under POL-ESC-06",
        },
    ]


def _build_agent_breakdown(
    *,
    config: dict[str, Any],
    preset: dict[str, Any],
    assessment_dict: dict[str, Any],
    policy_eval: dict[str, Any],
    explanation_source: str,
    llm_model: str,
    visual_executed: bool,
) -> list[dict[str, Any]]:
    factors_by_key = {f["factor_key"]: f for f in assessment_dict.get("factors", [])}
    beh_f = factors_by_key.get("behavioral_anomalies", {})
    grp_f = factors_by_key.get("graph_relationship_risk", {})
    vis_f = factors_by_key.get("visual_evidence_mismatch", {})
    vel_f = factors_by_key.get("return_frequency_velocity", {})
    clm_f = factors_by_key.get("claim_order_inconsistency", {})

    agents = [
        {
            "agent_code": "AG-01",
            "agent_name": "Claim Analysis",
            "status": "executed",
            "investigated": "Simulated claim metadata, return reason category, order/refund value, and weight consistency",
            "inputs_used": {
                "return_reason_category": config["reason_category"],
                "refund_amount_inr": config["refund_amount_inr"],
                "product_sku": config["product_sku"],
            },
            "findings": [clm_f.get("evidence_summary", preset["claim_factor"]["summary"])],
            "risk_impact": _factor_impact_direction(clm_f),
            "weighted_contribution": clm_f.get("weighted_contribution", 0.0),
            "weight_percent": clm_f.get("weight_percent", 10),
            "why_it_matters": "Claim/order discrepancies (such as courier weight delta or repeated narratives) establish baseline factual inconsistencies.",
        },
        {
            "agent_code": "AG-02",
            "agent_name": "Graph Investigation",
            "status": "executed",
            "investigated": "Synthetic device fingerprints, IP overlap, shipping PIN linkage, and flagged-account proximity",
            "inputs_used": {
                "flagged_links": config["flagged_links"],
                "scenario_type": config["scenario_type"],
            },
            "findings": [grp_f.get("evidence_summary", preset["graph_factor"]["summary"])],
            "risk_impact": _factor_impact_direction(grp_f),
            "weighted_contribution": grp_f.get("weighted_contribution", 0.0),
            "weight_percent": grp_f.get("weight_percent", 25),
            "why_it_matters": "Shared device or subnet relationships can reveal coordinated abuse rings, though shared households require analyst verification.",
        },
        {
            "agent_code": "AG-03",
            "agent_name": "Visual Evidence",
            "status": "executed" if visual_executed else "not_executed",
            "investigated": "Synthetic photo evidence availability, perceptual hash alignment, and structural indicators" if visual_executed else "Not executed — visual evidence disabled or unavailable in simulation settings",
            "inputs_used": {
                "include_evidence": config["include_evidence"],
                "visual_factor_missing": bool(vis_f.get("is_missing", True)),
            },
            "findings": [vis_f.get("evidence_summary")] if visual_executed else [],
            "risk_impact": _factor_impact_direction(vis_f) if visual_executed else "not_executed",
            "weighted_contribution": vis_f.get("weighted_contribution", 0.0),
            "weight_percent": vis_f.get("weight_percent", 25),
            "why_it_matters": (
                "Perceptual similarity and accessory geometry checks provide supporting signals when product photos are present."
                if visual_executed
                else "Not executed: missing visual evidence is scored neutrally at 0 and never inflates composite risk."
            ),
        },
        {
            "agent_code": "AG-04",
            "agent_name": "Behavioral Analysis",
            "status": "executed",
            "investigated": "Historical return ratio, category baseline deviation, Isolation Forest anomaly score, and 90-day velocity",
            "inputs_used": {
                "claims_90d": config["claims_90d"],
                "product_category": config["product_category"],
            },
            "findings": [
                beh_f.get("evidence_summary", preset["behavioral_factor"]["summary"]),
                vel_f.get("evidence_summary", preset["velocity_factor"]["summary"]),
            ],
            "risk_impact": (
                "increased_risk"
                if (_factor_impact_direction(beh_f) == "increased_risk" or _factor_impact_direction(vel_f) == "increased_risk")
                else _factor_impact_direction(beh_f)
            ),
            "weighted_contribution": round(
                float(beh_f.get("weighted_contribution", 0.0)) + float(vel_f.get("weighted_contribution", 0.0)), 2
            ),
            "weight_percent": int(beh_f.get("weight_percent", 25)) + int(vel_f.get("weight_percent", 15)),
            "why_it_matters": "Frequent short-latency claims and high return-to-order ratios drive behavioral and velocity risk weightings.",
        },
        {
            "agent_code": "AG-05",
            "agent_name": "Risk Intelligence",
            "status": "executed",
            "investigated": "Authoritative 5-factor policy-weighted composite risk calculation and guardrail evaluation",
            "inputs_used": {
                "data_completeness_pct": assessment_dict.get("data_completeness"),
                "confidence": assessment_dict.get("confidence"),
            },
            "findings": [
                f"Composite Score {assessment_dict.get('composite_score')}/100 ({assessment_dict.get('risk_category')}).",
                str(assessment_dict.get("critical_rule_applied", "")),
            ],
            "risk_impact": "increased_risk" if assessment_dict.get("risk_category") in ("High", "Critical") else "kept_risk_low",
            "weighted_contribution": assessment_dict.get("composite_score", 0.0),
            "weight_percent": 100,
            "why_it_matters": "Enforces transparent factor weights, prevents missing-data penalties, and applies Critical-band multi-factor guardrails.",
        },
        {
            "agent_code": "AG-06",
            "agent_name": "Policy Recommendation",
            "status": "executed",
            "investigated": f"Active policy {policy_eval.get('policy_version')} thresholds, category rules, and escalation conditions",
            "inputs_used": {
                "policy_version": policy_eval.get("policy_version"),
                "refund_amount_inr": config["refund_amount_inr"],
                "claims_90d": config["claims_90d"],
            },
            "findings": [
                *(r.get("message", "") for r in policy_eval.get("triggered_rules", [])),
                f"Policy action: {policy_eval.get('recommended_action')}",
            ],
            "risk_impact": "increased_risk" if policy_eval.get("triggered_rules") else "kept_risk_low",
            "weighted_contribution": None,
            "weight_percent": None,
            "why_it_matters": "Maps composite risk and claim parameters to operational controls (evidence requests, serial checks, or supervisor escalation).",
        },
        {
            "agent_code": "AG-07",
            "agent_name": "Explanation Synthesis",
            "status": "executed",
            "investigated": "Structured executive synthesis and uncertainty disclosure grounded strictly in AG-01 through AG-06 outputs",
            "inputs_used": {
                "explanation_source": explanation_source,
                "llm_model": llm_model if explanation_source == "gemini" else "deterministic_template",
            },
            "findings": [
                f"Synthesized structured justification via {explanation_source} without modifying risk score or policy output.",
            ],
            "risk_impact": "neutral",
            "weighted_contribution": None,
            "weight_percent": None,
            "why_it_matters": "Translates quantitative risk factors and policy triggers into transparent analyst-ready reasoning.",
        },
    ]
    return agents


def _compute_engine_counterfactuals(
    *,
    sim_id: str,
    exec_id: str,
    policy: dict[str, Any],
    config: dict[str, Any],
    preset: dict[str, Any],
    base_assessment: dict[str, Any],
    base_policy_eval: dict[str, Any],
    visual_factor: dict[str, Any],
) -> list[dict[str, Any]]:
    base_score = float(base_assessment["composite_score"])
    base_cat = str(base_assessment["risk_category"])
    refund_amt = float(config["refund_amount_inr"])
    prod_ctx = {"category": config["product_category"], "return_window_days": config["return_window_days"]}
    claim_ctx = {"claim_id": sim_id, "refund_amount_inr": refund_amt, "created_at": datetime.now(timezone.utc)}

    scenarios = [
        {
            "key": "clean_behavioral_velocity",
            "title": "If customer had clean return history & low velocity",
            "claim_factor": preset["claim_factor"],
            "graph_factor": preset["graph_factor"],
            "visual_factor": visual_factor,
            "behavioral_factor": {"raw_score": 5.0, "is_missing": False, "summary": "Counterfactual clean return ratio (<8%)."},
            "velocity_factor": {"raw_score": 5.0, "is_missing": False, "summary": "Counterfactual 1 claim in 90d."},
            "claims_90d": 1,
            "flagged_links": config["flagged_links"],
            "ev_count": 0 if visual_factor.get("is_missing") else 1,
        },
        {
            "key": "no_graph_links",
            "title": "If no shared device / flagged-account graph links were present",
            "claim_factor": preset["claim_factor"],
            "graph_factor": {"raw_score": 0.0, "is_missing": False, "summary": "Counterfactual unique device/IP with zero linked accounts."},
            "visual_factor": visual_factor,
            "behavioral_factor": preset["behavioral_factor"],
            "velocity_factor": preset["velocity_factor"],
            "claims_90d": config["claims_90d"],
            "flagged_links": 0,
            "ev_count": 0 if visual_factor.get("is_missing") else 1,
        },
        {
            "key": "visual_evidence_unavailable",
            "title": "If visual evidence were unavailable or excluded (neutral scoring)",
            "claim_factor": preset["claim_factor"],
            "graph_factor": preset["graph_factor"],
            "visual_factor": {"raw_score": 0.0, "is_missing": True, "missing_reason": "Counterfactual omitted visual evidence (scored neutrally at 0).", "summary": "No visual evidence."},
            "behavioral_factor": preset["behavioral_factor"],
            "velocity_factor": preset["velocity_factor"],
            "claims_90d": config["claims_90d"],
            "flagged_links": config["flagged_links"],
            "ev_count": 0,
        },
    ]

    outcomes: list[dict[str, Any]] = []
    for cf in scenarios:
        cf_ass = evaluate_risk(
            claim_id=sim_id,
            investigation_id=exec_id,
            policy=policy,
            claim_factor=cf["claim_factor"],
            graph_factor=cf["graph_factor"],
            visual_factor=cf["visual_factor"],
            behavioral_factor=cf["behavioral_factor"],
            velocity_factor=cf["velocity_factor"],
            counter_evidence=preset["counter"],
        )
        cf_pol = evaluate_policy_rules(
            policy=policy,
            claim=claim_ctx,
            order=None,
            product=prod_ctx,
            behavioral_metrics={"claims_90d": cf["claims_90d"]},
            composite_score=cf_ass.composite_score,
            risk_category=cf_ass.risk_category,
            evidence_count=cf["ev_count"],
            flagged_links_count=cf["flagged_links"],
        )
        delta = round(cf_ass.composite_score - base_score, 1)
        outcomes.append({
            "counterfactual_key": cf["key"],
            "scenario_question": cf["title"],
            "calculation_type": "engine_counterfactual_run",
            "resulting_score": cf_ass.composite_score,
            "score_delta": delta,
            "resulting_risk_category": cf_ass.risk_category,
            "category_changed": cf_ass.risk_category != base_cat,
            "resulting_recommended_action": cf_pol["recommended_action"],
            "action_changed": cf_pol["recommended_action"] != base_policy_eval["recommended_action"],
        })
    return outcomes


def _run_isolated_scoring_and_explanation(
    db: Database,
    *,
    sim_id: str,
    exec_id: str,
    config: dict[str, Any],
) -> dict[str, Any]:
    preset = SCENARIO_PRESETS[config["scenario_type"]]
    policy = get_active_policy(db)

    # Respect user configuration for evidence inclusion without fabricating visual signals
    if not config["include_evidence"] or preset["visual_factor"].get("is_missing"):
        visual_factor = {
            "raw_score": 0.0,
            "is_missing": True,
            "missing_reason": "Visual evidence excluded or unavailable in simulation configuration (scored neutrally at 0).",
            "summary": "No visual evidence supplied (AG-03 not executed).",
        }
        visual_executed = False
    else:
        visual_factor = dict(preset["visual_factor"])
        visual_executed = True

    assessment = evaluate_risk(
        claim_id=sim_id,
        investigation_id=exec_id,
        policy=policy,
        claim_factor=preset["claim_factor"],
        graph_factor=preset["graph_factor"],
        visual_factor=visual_factor,
        behavioral_factor=preset["behavioral_factor"],
        velocity_factor=preset["velocity_factor"],
        counter_evidence=preset["counter"],
    )
    assessment_dict = assessment.model_dump()
    evidence_count = 1 if visual_executed else 0

    policy_eval = evaluate_policy_rules(
        policy=policy,
        claim={
            "claim_id": sim_id,
            "refund_amount_inr": config["refund_amount_inr"],
            "created_at": datetime.now(timezone.utc),
        },
        order=None,
        product={
            "category": config["product_category"],
            "return_window_days": config["return_window_days"],
        },
        behavioral_metrics={"claims_90d": config["claims_90d"]},
        composite_score=assessment.composite_score,
        risk_category=assessment.risk_category,
        evidence_count=evidence_count,
        flagged_links_count=config["flagged_links"],
    )

    policy_conditions = _build_policy_conditions(
        policy=policy,
        config=config,
        assessment_dict=assessment_dict,
        policy_eval=policy_eval,
        evidence_count=evidence_count,
    )

    # Deterministic structured summary baseline
    factor_rows = []
    increased_factors: list[str] = []
    neutral_low_factors: list[str] = []
    missing_factors: list[str] = []

    for f in assessment_dict["factors"]:
        impact = _factor_impact_direction(f)
        if impact == "insufficient_data":
            missing_factors.append(f["factor_name"])
        elif impact == "increased_risk":
            increased_factors.append(f"{f['factor_name']} (+{f['weighted_contribution']} pts)")
        else:
            neutral_low_factors.append(f"{f['factor_name']} (+{f['weighted_contribution']} pts)")
        factor_rows.append({
            **f,
            "impact_direction": impact,
        })

    deterministic_exec_summary = (
        f"Simulated scenario '{config['scenario_label']}' for synthetic customer '{config['customer_name']}' "
        f"(INR {config['refund_amount_inr']:,.2f}, category: {config['reason_category']}) produced a composite heuristic "
        f"risk score of {assessment.composite_score}/100 ({assessment.risk_category}). "
        f"Policy {policy_eval['policy_version']} recommends '{policy_eval['recommended_action']}'. "
        f"Confidence is {assessment.confidence} with {assessment.data_completeness}% data completeness."
    )

    settings = get_settings()
    runtime = resolve_runtime_config(db)
    provider = runtime.get("llm_provider", "none")
    model = _normalize_gemini_model(runtime.get("llm_model"))

    explanation_source = "deterministic_fallback"
    llm_error: str | None = None
    gemini_structured = None

    if provider == "gemini":
        gemini_key = (settings.GEMINI_API_KEY or settings.LLM_API_KEY or "").strip()
        if not gemini_key:
            llm_error = "GEMINI_API_KEY not configured in local environment; deterministic fallback used."
        else:
            sanitized_prompt_payload = {
                "simulation_id": sim_id,
                "execution_id": exec_id,
                "scenario_type": config["scenario_type"],
                "scenario_label": config["scenario_label"],
                "return_reason_category": config["reason_category"],
                "return_reason_text": config["reason_text"],
                "refund_amount_inr": config["refund_amount_inr"],
                "product_category": config["product_category"],
                "authoritative_risk_score": assessment.composite_score,
                "authoritative_risk_category": assessment.risk_category,
                "confidence": assessment.confidence,
                "data_completeness_pct": assessment.data_completeness,
                "critical_rule_applied": assessment.critical_rule_applied,
                "risk_factors": [
                    {
                        "factor": f["factor_name"],
                        "weight_pct": f["weight_percent"],
                        "raw_score": f["raw_factor_score"],
                        "contribution": f["weighted_contribution"],
                        "is_missing": f["is_missing"],
                        "summary": f["evidence_summary"],
                    }
                    for f in assessment_dict["factors"]
                ],
                "policy_guidance": {
                    "policy_version": policy_eval["policy_version"],
                    "recommended_action": policy_eval["recommended_action"],
                    "triggered_rules": policy_eval["triggered_rules"],
                },
                "missing_evidence": assessment.missing_evidence,
                "counter_evidence": assessment.counter_evidence,
            }
            gemini_structured, llm_error = ExplanationAgent()._call_gemini(
                prompt_payload=sanitized_prompt_payload,
                model=model,
                api_key=gemini_key,
            )
            if gemini_structured is not None:
                explanation_source = "gemini"
    elif provider != "none":
        llm_error = f"LLM provider '{provider}' fallback to deterministic structured template in simulation lab."

    exec_narrative = (
        gemini_structured.investigation_summary
        if gemini_structured is not None
        else deterministic_exec_summary
    )
    risk_narrative = (
        gemini_structured.risk_explanation
        if gemini_structured is not None
        else (
            f"Composite score {assessment.composite_score}/100 ({assessment.risk_category}) equals the exact sum of active policy "
            f"factor weights. {assessment.critical_rule_applied}"
        )
    )
    confidence_note = (
        gemini_structured.confidence_or_uncertainty
        if gemini_structured is not None
        else (
            f"Assessment confidence is {assessment.confidence} with {assessment.data_completeness}% data completeness. "
            "Heuristic weighted scores summarize configured scenario signals and never prove fraud intent."
        )
    )

    agent_breakdown = _build_agent_breakdown(
        config=config,
        preset=preset,
        assessment_dict=assessment_dict,
        policy_eval=policy_eval,
        explanation_source=explanation_source,
        llm_model=model,
        visual_executed=visual_executed,
    )

    counterfactuals = _compute_engine_counterfactuals(
        sim_id=sim_id,
        exec_id=exec_id,
        policy=policy,
        config=config,
        preset=preset,
        base_assessment=assessment_dict,
        base_policy_eval=policy_eval,
        visual_factor=visual_factor,
    )

    evidence_and_indicators = {
        "observed_facts": [
            f"Configured refund amount: INR {config['refund_amount_inr']:,.2f} ({config['product_category']})",
            f"Claim reason category: {config['reason_category']} — {config['reason_text']}",
            f"Configured 90-day claim count: {config['claims_90d']} · Configured flagged links: {config['flagged_links']}",
        ],
        "derived_signals": [
            assessment_dict["factors"][4]["evidence_summary"],
            f"Policy rule evaluations ({policy_eval['policy_version']}): {len(policy_eval['triggered_rules'])} rules triggered",
        ],
        "statistical_anomalies": [
            assessment_dict["factors"][0]["evidence_summary"],
            assessment_dict["factors"][3]["evidence_summary"],
        ],
        "graph_relationships": [
            assessment_dict["factors"][1]["evidence_summary"],
        ],
        "model_interpretations": (
            list(gemini_structured.key_findings)
            if gemini_structured is not None
            else [
                f"Risk Engine band '{assessment.risk_category}' derived strictly from policy factor contributions.",
                f"Policy Engine recommended '{policy_eval['recommended_action']}'.",
            ]
        ),
        "missing_or_insufficient": (
            list(assessment.missing_evidence)
            or (list(gemini_structured.evidence_gaps) if gemini_structured else [])
            or ["Synthetic scenario values do not include live courier telemetry or physical inspection photos."]
        ),
    }

    limitations = [
        "All inputs are synthetic simulation scenario parameters rather than live customer transaction logs.",
        "Heuristic factor scores and Isolation Forest signals represent supporting triage indicators, not proof of intent or guilt.",
        *(assessment.missing_evidence or []),
    ]
    if not visual_executed:
        limitations.append("AG-03 Visual Evidence did not execute because visual evidence was omitted/disabled; scored neutrally at 0%.")
    if explanation_source == "deterministic_fallback":
        limitations.append(
            f"Narrative explanation used deterministic fallback ({llm_error or 'Gemini unavailable/disabled'}); scoring remained deterministic."
        )

    explanation_justification = {
        "executive_summary": {
            "scenario_simulated": f"{config['scenario_label']} ({config['scenario_type']})",
            "what_happened": config["reason_text"],
            "final_result": f"{assessment.composite_score}/100 ({assessment.risk_category}) · Action: {policy_eval['recommended_action']}",
            "risk_category": assessment.risk_category,
            "narrative": exec_narrative,
            "what_it_means": (
                f"Under policy {policy_eval['policy_version']}, this synthetic profile falls in the {assessment.risk_category} risk tier "
                f"and triggers '{policy_eval['recommended_action']}'."
            ),
        },
        "risk_score_justification": {
            "composite_score": assessment.composite_score,
            "risk_category": assessment.risk_category,
            "confidence": assessment.confidence,
            "data_completeness": assessment.data_completeness,
            "critical_rule_applied": assessment.critical_rule_applied,
            "narrative": risk_narrative,
            "factors": factor_rows,
            "increased_risk_factors": increased_factors,
            "low_or_neutral_factors": neutral_low_factors,
            "insufficient_data_factors": missing_factors,
        },
        "agent_by_agent": agent_breakdown,
        "evidence_and_indicators": evidence_and_indicators,
        "policy_justification": {
            "policy_version": policy_eval["policy_version"],
            "recommended_action": policy_eval["recommended_action"],
            "eligible_for_auto_refund": policy_eval["eligible_for_auto_refund"],
            "triggered_rules": policy_eval["triggered_rules"],
            "recommendations": policy_eval["recommendations"],
            "conditions_evaluated": policy_conditions,
            "why_recommended": (
                f"Action '{policy_eval['recommended_action']}' follows policy {policy_eval['policy_version']} thresholds based on "
                f"{len(policy_eval['triggered_rules'])} triggered rule(s) and {assessment.risk_category} risk classification."
            ),
        },
        "alternative_outcomes": counterfactuals,
        "limitations_and_confidence": {
            "confidence": assessment.confidence,
            "data_completeness": assessment.data_completeness,
            "uncertainty_statement": confidence_note,
            "missing_inputs": list(assessment.missing_evidence),
            "limitations": limitations,
            "fallback_used": explanation_source != "gemini",
            "llm_error": llm_error,
        },
        "final_conclusion": {
            "conclusion": (
                f"Based strictly on the {len([f for f in factor_rows if not f['is_missing']])} active risk factors under policy "
                f"{policy_eval['policy_version']}, the scenario scored {assessment.composite_score}/100 ({assessment.risk_category}) "
                f"with recommended action '{policy_eval['recommended_action']}'."
            ),
            "experimental_disclaimer": (
                "Experimental Simulation Notice: Simulation results are experimental, run in an isolated synthetic context, "
                "and never represent a real customer investigation, refund action, or automated fraud verdict."
            ),
        },
        "generation_metadata": {
            "explanation_source": explanation_source,
            "llm_provider": provider if explanation_source == "gemini" else "deterministic",
            "llm_model": model if explanation_source == "gemini" else "deterministic_template",
            "llm_error": llm_error,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "authoritative_score_locked": True,
        },
    }

    summary = (
        f"[SYNTHETIC SIMULATION · {config['scenario_label']}] Composite score {assessment.composite_score}/100 ({assessment.risk_category}). "
        f"{assessment.critical_rule_applied} Recommended action: {policy_eval['recommended_action']}."
    )

    return {
        "execution_id": exec_id,
        "simulation_id": sim_id,
        "status": "completed",
        "is_synthetic": True,
        "isolated_context": True,
        "inputs_used": config,
        "assessment": assessment_dict,
        "policy_evaluation": policy_eval,
        "agent_breakdown": agent_breakdown,
        "explanation_justification": explanation_justification,
        "generation_metadata": explanation_justification["generation_metadata"],
        "summary": summary,
    }


def create_simulation(
    db: Database,
    *,
    req: SimulationCreateRequest,
    actor: dict[str, Any],
) -> dict[str, Any]:
    name = _clean_text(req.name, "name", 3)
    description = _clean_text(req.description, "description", 4)
    config = _resolve_config(
        db,
        scenario_type=req.scenario_type,
        customer_name=req.customer_name,
        product_sku=req.product_sku,
        refund_amount_inr=req.refund_amount_inr,
        include_evidence=req.include_evidence,
        claims_90d_override=req.claims_90d_override,
        flagged_links_override=req.flagged_links_override,
        custom_notes=req.custom_notes,
    )
    now = datetime.now(timezone.utc)
    sim_id = f"SIM-{uuid4().hex[:8].upper()}"

    doc = {
        "simulation_id": sim_id,
        "name": name,
        "description": description,
        "scenario_type": config["scenario_type"],
        "scenario_label": config["scenario_label"],
        "configuration": config,
        "created_by_id": actor["user_code"],
        "created_by_name": actor.get("full_name", actor["email"]),
        "created_by_email": actor["email"],
        "created_by_role": actor.get("role", ""),
        "created_at": now,
        "updated_at": now,
        "execution_status": "draft",
        "execution_count": 0,
        "last_executed_at": None,
        "latest_execution_id": None,
        "latest_execution": None,
        "latest_risk_score": None,
        "latest_risk_category": None,
        "is_deleted": False,
        "deleted_at": None,
        "deleted_by_id": None,
        "deleted_by_email": None,
        "is_synthetic": True,
    }
    db["simulations"].insert_one(doc)
    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="SIMULATION_CREATED",
        record_ref=sim_id,
        details={"scenario_type": config["scenario_type"], "name": name},
        is_synthetic=True,
    )
    return doc


def list_simulations(
    db: Database,
    *,
    include_archived: bool = False,
    status_filter: str | None = None,
    scenario_type: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    active_filter: dict[str, Any] = {"is_deleted": False}
    all_active = list(db["simulations"].find(active_filter).sort("updated_at", DESCENDING))
    archived_count = db["simulations"].count_documents({"is_deleted": True})

    completed_cnt = sum(1 for s in all_active if s.get("execution_status") == "completed")
    running_cnt = sum(1 for s in all_active if s.get("execution_status") == "running")
    failed_cnt = sum(1 for s in all_active if s.get("execution_status") == "failed")
    draft_cnt = sum(1 for s in all_active if s.get("execution_status") == "draft")
    recently_executed = [
        {
            "simulation_id": s["simulation_id"],
            "name": s["name"],
            "scenario_label": s.get("scenario_label"),
            "execution_status": s.get("execution_status"),
            "last_executed_at": s.get("last_executed_at"),
            "latest_risk_score": s.get("latest_risk_score"),
            "latest_risk_category": s.get("latest_risk_category"),
        }
        for s in sorted(
            (x for x in all_active if x.get("last_executed_at") is not None),
            key=lambda x: str(x.get("last_executed_at") or ""),
            reverse=True,
        )[:5]
    ]

    query: dict[str, Any] = {} if include_archived else {"is_deleted": False}
    if status_filter and status_filter != "all":
        if status_filter == "archived":
            query["is_deleted"] = True
        else:
            query["execution_status"] = status_filter
    if scenario_type and scenario_type != "all":
        query["scenario_type"] = scenario_type
    if search and search.strip():
        q = search.strip()
        query["$or"] = [
            {"name": {"$regex": q, "$options": "i"}},
            {"simulation_id": {"$regex": q, "$options": "i"}},
            {"description": {"$regex": q, "$options": "i"}},
            {"scenario_label": {"$regex": q, "$options": "i"}},
        ]

    items = list(db["simulations"].find(query).sort("updated_at", DESCENDING))
    return {
        "items": items,
        "overview": {
            "total_simulations": len(all_active),
            "completed_simulations": completed_cnt,
            "running_simulations": running_cnt,
            "failed_simulations": failed_cnt,
            "draft_simulations": draft_cnt,
            "archived_simulations": archived_count,
            "recently_executed": recently_executed,
        },
    }


def get_simulation_detail(db: Database, *, simulation_id: str) -> dict[str, Any] | None:
    sim = db["simulations"].find_one({"simulation_id": simulation_id})
    if not sim:
        return None
    history = list(
        db["simulation_executions"].find({"simulation_id": simulation_id}).sort("executed_at", DESCENDING).limit(25)
    )
    return {"simulation": sim, "execution_history": history}


def update_simulation(
    db: Database,
    *,
    simulation_id: str,
    req: SimulationUpdateRequest,
    actor: dict[str, Any],
) -> dict[str, Any]:
    sim = db["simulations"].find_one({"simulation_id": simulation_id})
    if not sim:
        raise LookupError(f"Simulation '{simulation_id}' not found.")
    if sim.get("is_deleted"):
        raise PermissionError("Archived simulations must be restored before editing configuration.")
    if sim.get("execution_status") == "running":
        raise SimulationConflictError("Cannot edit simulation while an execution is actively running.")

    cur_cfg = dict(sim.get("configuration") or {})
    new_name = _clean_text(req.name, "name", 3) if req.name is not None else sim["name"]
    new_desc = _clean_text(req.description, "description", 4) if req.description is not None else sim["description"]
    new_cfg = _resolve_config(
        db,
        scenario_type=req.scenario_type or cur_cfg.get("scenario_type") or sim["scenario_type"],
        customer_name=req.customer_name if req.customer_name is not None else cur_cfg.get("customer_name", "Synthetic Test Subject"),
        product_sku=req.product_sku if req.product_sku is not None else cur_cfg.get("product_sku"),
        refund_amount_inr=req.refund_amount_inr if req.refund_amount_inr is not None else cur_cfg.get("refund_amount_inr"),
        include_evidence=req.include_evidence if req.include_evidence is not None else bool(cur_cfg.get("include_evidence", True)),
        claims_90d_override=req.claims_90d_override if req.claims_90d_override is not None else cur_cfg.get("claims_90d"),
        flagged_links_override=req.flagged_links_override if req.flagged_links_override is not None else cur_cfg.get("flagged_links"),
        custom_notes=req.custom_notes if req.custom_notes is not None else cur_cfg.get("custom_notes"),
    )

    now = datetime.now(timezone.utc)
    updated = db["simulations"].find_one_and_update(
        {"simulation_id": simulation_id, "is_deleted": False, "execution_status": {"$ne": "running"}},
        {
            "$set": {
                "name": new_name,
                "description": new_desc,
                "scenario_type": new_cfg["scenario_type"],
                "scenario_label": new_cfg["scenario_label"],
                "configuration": new_cfg,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise SimulationConflictError("Simulation state changed concurrently during update.")

    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="SIMULATION_UPDATED",
        record_ref=simulation_id,
        details={"scenario_type": new_cfg["scenario_type"], "name": new_name},
        is_synthetic=True,
    )
    return updated


def execute_saved_simulation(
    db: Database,
    *,
    simulation_id: str,
    actor: dict[str, Any],
) -> dict[str, Any]:
    existing = db["simulations"].find_one({"simulation_id": simulation_id})
    if not existing:
        raise LookupError(f"Simulation '{simulation_id}' not found.")
    if existing.get("is_deleted"):
        raise PermissionError(f"Simulation '{simulation_id}' is deleted/archived and cannot be executed.")

    started_at = datetime.now(timezone.utc)
    locked = db["simulations"].find_one_and_update(
        {
            "simulation_id": simulation_id,
            "is_deleted": False,
            "execution_status": {"$ne": "running"},
        },
        {
            "$set": {
                "execution_status": "running",
                "updated_at": started_at,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not locked:
        raise SimulationConflictError(f"Simulation '{simulation_id}' already has an execution in progress.")

    exec_id = f"SIMEXE-{uuid4().hex[:8].upper()}"
    config = dict(locked.get("configuration") or {})

    try:
        result = _run_isolated_scoring_and_explanation(
            db,
            sim_id=simulation_id,
            exec_id=exec_id,
            config=config,
        )
        completed_at = datetime.now(timezone.utc)
        exec_doc = {
            **result,
            "executed_by_id": actor["user_code"],
            "executed_by_name": actor.get("full_name", actor["email"]),
            "executed_by_email": actor["email"],
            "started_at": started_at,
            "executed_at": completed_at,
            "duration_ms": int((completed_at - started_at).total_seconds() * 1000),
            "error_message": None,
        }
        db["simulation_executions"].insert_one(exec_doc)
        db["simulations"].update_one(
            {"simulation_id": simulation_id},
            {
                "$set": {
                    "execution_status": "completed",
                    "last_executed_at": completed_at,
                    "updated_at": completed_at,
                    "latest_execution_id": exec_id,
                    "latest_execution": exec_doc,
                    "latest_risk_score": exec_doc["assessment"]["composite_score"],
                    "latest_risk_category": exec_doc["assessment"]["risk_category"],
                },
                "$inc": {"execution_count": 1},
            },
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="SIMULATION_EXECUTED",
            record_ref=simulation_id,
            details={
                "execution_id": exec_id,
                "scenario_type": config.get("scenario_type"),
                "composite_score": exec_doc["assessment"]["composite_score"],
                "explanation_source": exec_doc["generation_metadata"]["explanation_source"],
            },
            is_synthetic=True,
        )
        return exec_doc
    except Exception as exc:
        failed_at = datetime.now(timezone.utc)
        fail_doc = {
            "execution_id": exec_id,
            "simulation_id": simulation_id,
            "status": "failed",
            "is_synthetic": True,
            "isolated_context": True,
            "inputs_used": config,
            "executed_by_id": actor["user_code"],
            "executed_by_email": actor["email"],
            "started_at": started_at,
            "executed_at": failed_at,
            "error_message": str(exc)[:400],
            "assessment": None,
            "policy_evaluation": None,
            "agent_breakdown": [],
            "explanation_justification": None,
            "summary": f"Simulation execution failed: {str(exc)[:250]}",
        }
        db["simulation_executions"].insert_one(fail_doc)
        db["simulations"].update_one(
            {"simulation_id": simulation_id},
            {
                "$set": {
                    "execution_status": "failed",
                    "last_executed_at": failed_at,
                    "updated_at": failed_at,
                    "latest_execution_id": exec_id,
                    "latest_execution": fail_doc,
                },
                "$inc": {"execution_count": 1},
            },
        )
        record_audit_event(
            db,
            actor_id=actor["user_code"],
            actor_email=actor["email"],
            event_type="SIMULATION_EXECUTION_FAILED",
            record_ref=simulation_id,
            details={"execution_id": exec_id, "error": str(exc)[:200]},
            is_synthetic=True,
        )
        raise


def soft_delete_simulation(
    db: Database,
    *,
    simulation_id: str,
    actor: dict[str, Any],
) -> dict[str, Any]:
    existing = db["simulations"].find_one({"simulation_id": simulation_id})
    if not existing:
        raise LookupError(f"Simulation '{simulation_id}' not found.")
    if existing.get("is_deleted"):
        raise PermissionError(f"Simulation '{simulation_id}' is already deleted/archived.")
    if existing.get("execution_status") == "running":
        raise SimulationConflictError("Cannot delete a simulation while execution is actively running.")

    now = datetime.now(timezone.utc)
    updated = db["simulations"].find_one_and_update(
        {"simulation_id": simulation_id, "is_deleted": False, "execution_status": {"$ne": "running"}},
        {
            "$set": {
                "is_deleted": True,
                "deleted_at": now,
                "deleted_by_id": actor["user_code"],
                "deleted_by_email": actor["email"],
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise SimulationConflictError("Simulation state changed concurrently during deletion.")

    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="SIMULATION_DELETED",
        record_ref=simulation_id,
        details={"name": existing.get("name"), "soft_delete": True},
        is_synthetic=True,
    )
    return updated


def restore_simulation(
    db: Database,
    *,
    simulation_id: str,
    actor: dict[str, Any],
) -> dict[str, Any]:
    existing = db["simulations"].find_one({"simulation_id": simulation_id})
    if not existing:
        raise LookupError(f"Simulation '{simulation_id}' not found.")
    if not existing.get("is_deleted"):
        raise PermissionError(f"Simulation '{simulation_id}' is not archived.")

    now = datetime.now(timezone.utc)
    updated = db["simulations"].find_one_and_update(
        {"simulation_id": simulation_id, "is_deleted": True},
        {
            "$set": {
                "is_deleted": False,
                "deleted_at": None,
                "deleted_by_id": None,
                "deleted_by_email": None,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="SIMULATION_RESTORED",
        record_ref=simulation_id,
        details={"name": existing.get("name")},
        is_synthetic=True,
    )
    return updated


def run_simulation(db: Database, req: SimulationRequest, actor_id: str, actor_email: str) -> dict[str, Any]:
    """Ad-hoc stateless simulation run (kept compatible with /api/v1/simulation/run)."""
    preset = SCENARIO_PRESETS[req.scenario_type]
    sim_id = f"SIM-{uuid4().hex[:6].upper()}"
    claim_id = f"CLM-SIM-{uuid4().hex[:4].upper()}"
    refund_amt = req.refund_amount_inr or preset["default_amount"]

    if req.persist_claim:
        cust_id = f"CUST-SIM-{uuid4().hex[:4].upper()}"
        ord_id = f"ORD-SIM-{uuid4().hex[:4].upper()}"
        sku = req.product_sku or "WH-400BLK"
        now = datetime.now(timezone.utc)
        db["customers"].insert_one({
            "customer_id": cust_id,
            "full_name": f"{req.customer_name} (Synthetic)",
            "email": f"{cust_id.lower()}@synthetic.returnshield.in",
            "phone_masked": "+91-98XXXX9999",
            "city": "Pune",
            "pin_code": "411038",
            "address_line": "Synthetic Lab Test Address, Kothrud",
            "upi_verified": True,
            "device_ids": ["DEV-44109"] if req.scenario_type in ("suspicious_device_relationships", "multiple_account_activity") else [f"DEV-{uuid4().hex[:5].upper()}"],
            "ip_addresses": ["103.42.88.19"] if req.scenario_type == "multiple_account_activity" else ["103.88.14.22"],
            "created_at": now - timedelta(days=180),
            "is_synthetic": True,
        })
        db["orders"].insert_one({
            "order_id": ord_id,
            "customer_id": cust_id,
            "sku": sku,
            "quantity": 1,
            "order_value_inr": refund_amt,
            "payment_method": "UPI",
            "ordered_at": now - timedelta(days=6),
            "delivered_at": now - timedelta(days=3),
            "outbound_weight_grams": 1180.0 if req.scenario_type == "empty_box_allegation" else 520.0,
            "shipping_city": "Pune",
            "shipping_pin": "411038",
            "is_synthetic": True,
        })
        db["return_claims"].insert_one({
            "claim_id": claim_id,
            "customer_id": cust_id,
            "order_id": ord_id,
            "product_sku": sku,
            "product_name": "Simulated Return Item",
            "return_reason_category": preset["reason_category"],
            "return_reason_text": req.custom_notes or preset["reason_text"],
            "refund_amount_inr": refund_amt,
            "courier_inbound_weight_grams": 210.0 if req.scenario_type == "empty_box_allegation" else 510.0,
            "status": "Queued for Agent Scoring",
            "risk_score": None,
            "risk_category": None,
            "assigned_analyst": actor_email,
            "created_at": now,
            "updated_at": now,
            "is_synthetic": True,
        })
        inv_res = run_full_investigation(
            db,
            claim_id=claim_id,
            actor_id=actor_id,
            actor_email=actor_email,
            persist=True,
        )
        return {
            "simulation_id": sim_id,
            "scenario_type": req.scenario_type,
            "scenario_label": preset["label"],
            "is_synthetic": True,
            "persisted_claim_id": claim_id,
            "assessment": inv_res["risk_assessment"],
            "policy_evaluation": inv_res["policy_evaluation"],
            "summary": inv_res["investigation"]["summary"],
        }

    config = _resolve_config(
        db,
        scenario_type=req.scenario_type,
        customer_name=req.customer_name,
        product_sku=req.product_sku,
        refund_amount_inr=req.refund_amount_inr,
        include_evidence=req.include_evidence,
        claims_90d_override=req.claims_90d_override,
        flagged_links_override=req.flagged_links_override,
        custom_notes=req.custom_notes,
    )
    exec_id = f"SIMEXE-{uuid4().hex[:8].upper()}"
    isolated_res = _run_isolated_scoring_and_explanation(
        db,
        sim_id=sim_id,
        exec_id=exec_id,
        config=config,
    )
    return {
        "simulation_id": sim_id,
        "execution_id": exec_id,
        "scenario_type": req.scenario_type,
        "scenario_label": preset["label"],
        "is_synthetic": True,
        "persisted_claim_id": None,
        "assessment": isolated_res["assessment"],
        "policy_evaluation": isolated_res["policy_evaluation"],
        "agent_breakdown": isolated_res["agent_breakdown"],
        "explanation_justification": isolated_res["explanation_justification"],
        "generation_metadata": isolated_res["generation_metadata"],
        "summary": isolated_res["summary"],
    }
