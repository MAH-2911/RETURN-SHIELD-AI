from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4
from pymongo.database import Database
from app.agents.orchestrator import get_active_policy, run_full_investigation
from app.policies.engine import evaluate_policy_rules
from app.risk_engine.scorer import evaluate_risk
from app.schemas.domain import SimulationRequest


SCENARIO_PRESETS: dict[str, dict[str, Any]] = {
    "normal_customer": {
        "label": "Normal Customer",
        "reason_category": "Size / Fit Issue",
        "reason_text": "Ordered wrong size; returning unused item with original tags intact.",
        "default_amount": 3499.0,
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


def run_simulation(db: Database, req: SimulationRequest, actor_id: str, actor_email: str) -> dict[str, Any]:
    preset = SCENARIO_PRESETS[req.scenario_type]
    policy = get_active_policy(db)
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

    assessment = evaluate_risk(
        claim_id=claim_id,
        investigation_id=sim_id,
        policy=policy,
        claim_factor=preset["claim_factor"],
        graph_factor=preset["graph_factor"],
        visual_factor=preset["visual_factor"],
        behavioral_factor=preset["behavioral_factor"],
        velocity_factor=preset["velocity_factor"],
        counter_evidence=preset["counter"],
    )

    policy_eval = evaluate_policy_rules(
        policy=policy,
        claim={"claim_id": claim_id, "refund_amount_inr": refund_amt, "created_at": datetime.now(timezone.utc)},
        order=None,
        product={"category": "Consumer Electronics", "return_window_days": 10},
        behavioral_metrics={"claims_90d": preset["claims_90d"]},
        composite_score=assessment.composite_score,
        risk_category=assessment.risk_category,
        evidence_count=0 if preset["visual_factor"].get("is_missing") else 1,
        flagged_links_count=preset["flagged_links"],
    )

    summary = (
        f"[SYNTHETIC SIMULATION · {preset['label']}] Composite score {assessment.composite_score}/100 ({assessment.risk_category}). "
        f"{assessment.critical_rule_applied} Recommended action: {policy_eval['recommended_action']}."
    )

    return {
        "simulation_id": sim_id,
        "scenario_type": req.scenario_type,
        "scenario_label": preset["label"],
        "is_synthetic": True,
        "persisted_claim_id": None,
        "assessment": assessment.model_dump(),
        "policy_evaluation": policy_eval,
        "summary": summary,
    }
