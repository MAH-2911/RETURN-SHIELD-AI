from difflib import SequenceMatcher
from typing import Any
from app.agents.base import BaseSpecialistAgent


class ClaimAnalysisAgent(BaseSpecialistAgent):
    agent_code = "AG-01"
    agent_name = "Claim Analysis Agent"
    tools_used = ["order_consistency_checker", "courier_weight_comparator", "reason_text_similarity"]

    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        db = context["db"]
        claim = context["claim"]
        order = context.get("order")
        product = context.get("product")
        claim_id = claim["claim_id"]

        findings: list[dict[str, Any]] = []
        missing_notes: list[str] = []
        counter_evidence: list[str] = []
        raw_score = 0.0
        verified_hard_override = False
        ref_id = f"REF-CA-{claim_id.split('-')[-1]}"

        if not order:
            missing_notes.append("Associated order record not found (scored neutrally at 0).")
            return {
                "status": "partial",
                "inputs_summary": {"claim_id": claim_id, "order_found": False},
                "outputs": {
                    "raw_score": 0.0,
                    "is_missing": True,
                    "missing_reason": "Order record missing for claim consistency check.",
                    "summary": "Order record missing; consistency check skipped neutrally.",
                    "evidence_refs": [ref_id],
                    "verified_hard_evidence_override": False,
                },
                "findings": findings,
                "evidence_refs": [ref_id],
                "fallback_used": True,
            }

        # 1. Refund vs Order value consistency
        refund_amt = float(claim.get("refund_amount_inr", 0.0))
        order_val = float(order.get("order_value_inr", 0.0))
        if order_val > 0 and refund_amt > order_val * 1.01:
            raw_score += 35.0
            findings.append({
                "finding_id": "FND-CA-01",
                "classification": "OBSERVED",
                "description": f"Requested refund ₹{refund_amt:,.0f} exceeds order total ₹{order_val:,.0f}.",
                "source_ref": ref_id,
                "confidence": 0.98,
            })

        # 2. Courier inbound vs outbound weight discrepancy (empty-box / swap signal)
        inbound_w = claim.get("courier_inbound_weight_grams")
        outbound_w = order.get("outbound_weight_grams")
        if inbound_w is None:
            missing_notes.append("Courier inbound weight log pending (scored neutrally at 0).")
        elif outbound_w and outbound_w > 0:
            diff_ratio = abs(float(outbound_w) - float(inbound_w)) / float(outbound_w)
            if diff_ratio >= 0.55:
                raw_score += 50.0
                verified_hard_override = "empty" in claim.get("return_reason_text", "").lower() or "empty" in claim.get("return_reason_category", "").lower()
                findings.append({
                    "finding_id": "FND-CA-02",
                    "classification": "OBSERVED",
                    "description": (
                        f"Courier weight variance: outbound {outbound_w:.0f}g vs inbound {float(inbound_w):.0f}g "
                        f"({diff_ratio * 100:.1f}% difference)."
                    ),
                    "source_ref": ref_id,
                    "confidence": 0.92,
                })
            elif diff_ratio >= 0.25:
                raw_score += 28.0
                findings.append({
                    "finding_id": "FND-CA-02",
                    "classification": "OBSERVED",
                    "description": f"Moderate parcel weight variance ({diff_ratio * 100:.1f}%) detected at inbound hub.",
                    "source_ref": ref_id,
                    "confidence": 0.85,
                })
            else:
                counter_evidence.append(
                    f"Inbound courier weight ({float(inbound_w):.0f}g) aligns closely with outbound weight ({outbound_w:.0f}g)."
                )

        # 3. Prior claim reason text similarity (template/copy-paste indicator)
        cur_reason = (claim.get("return_reason_text") or "").strip().lower()
        prior_claims = list(
            db["return_claims"].find(
                {"customer_id": claim["customer_id"], "claim_id": {"$ne": claim_id}},
                {"claim_id": 1, "return_reason_text": 1},
            )
        )
        max_sim = 0.0
        sim_claim_id = None
        for pc in prior_claims:
            pr = (pc.get("return_reason_text") or "").strip().lower()
            if cur_reason and pr:
                ratio = SequenceMatcher(None, cur_reason, pr).ratio()
                if ratio > max_sim:
                    max_sim = ratio
                    sim_claim_id = pc["claim_id"]

        if max_sim >= 0.78:
            raw_score += 25.0
            findings.append({
                "finding_id": "FND-CA-03",
                "classification": "INFERRED",
                "description": f"Claim narrative is {max_sim * 100:.0f}% textually similar to prior claim {sim_claim_id}.",
                "source_ref": ref_id,
                "confidence": 0.78,
            })

        # 4. Cross-check pre-extracted OCR document evidence (invoices/receipts/shipping labels)
        ev_docs = list(db["evidence"].find({"claim_id": claim_id}, {"evidence_id": 1, "analysis.ocr_metadata": 1}))
        for ev in ev_docs:
            meta = (ev.get("analysis") or {}).get("ocr_metadata") or {}
            det_orders = [o.replace(" ", "").replace("_", "").replace("-", "") for o in meta.get("detected_order_ids", [])]
            norm_ord = str(order.get("order_id", "")).upper().replace("-", "")
            if det_orders and norm_ord and norm_ord not in det_orders:
                raw_score += 20.0
                findings.append({
                    "finding_id": "FND-CA-OCR",
                    "classification": "OBSERVED",
                    "description": f"Evidence {ev['evidence_id']} OCR Order ID(s) {meta.get('detected_order_ids')} conflict with {order.get('order_id')}.",
                    "source_ref": ref_id,
                    "confidence": 0.85,
                })

        # 5. Suspicious keywords / pattern flags
        reason_cat = (claim.get("return_reason_category") or "").lower()
        if any(k in reason_cat for k in ("empty", "wrong", "missing")) and raw_score < 25:
            raw_score += 18.0
            findings.append({
                "finding_id": "FND-CA-04",
                "classification": "HYPOTHESIS",
                "description": f"Claim category '{claim.get('return_reason_category')}' warrants physical verification of returned parcel contents.",
                "source_ref": ref_id,
                "confidence": 0.65,
            })

        raw_score = round(min(100.0, raw_score), 1)
        summary = (
            findings[0]["description"]
            if findings
            else "Order, refund amount, and claim metadata are internally consistent."
        )

        return {
            "status": "completed",
            "inputs_summary": {
                "claim_id": claim_id,
                "order_id": order["order_id"],
                "sku": order.get("sku"),
                "inbound_weight_present": inbound_w is not None,
            },
            "outputs": {
                "raw_score": raw_score,
                "is_missing": False,
                "extra_missing_notes": missing_notes,
                "counter_evidence": counter_evidence,
                "summary": summary,
                "evidence_refs": [ref_id],
                "verified_hard_evidence_override": verified_hard_override,
                "max_prior_reason_similarity": round(max_sim, 2),
                "product_name": (product or {}).get("name", "Unknown Product"),
            },
            "findings": findings,
            "evidence_refs": [ref_id],
        }
