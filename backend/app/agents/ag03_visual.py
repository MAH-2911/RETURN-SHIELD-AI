from pathlib import Path
from typing import Any
from app.agents.base import BaseSpecialistAgent
from app.core.config import get_settings
from app.cv.evidence import analyze_image_evidence, ensure_catalog_reference_image, find_duplicate_evidence


class VisualEvidenceAgent(BaseSpecialistAgent):
    agent_code = "AG-03"
    agent_name = "Visual Evidence Agent"
    tools_used = ["phash_compare", "duplicate_image_detector", "opencv_histogram_diff", "tesseract_ocr_pipeline"]

    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        db = context["db"]
        claim = context["claim"]
        order = context.get("order") or {}
        product = context.get("product")
        claim_id = claim["claim_id"]
        ref_id = f"REF-VE-{claim_id.split('-')[-1]}"

        evidence_docs = list(db["evidence"].find({"claim_id": claim_id}))
        if not evidence_docs:
            return {
                "status": "skipped",
                "inputs_summary": {"claim_id": claim_id, "evidence_count": 0},
                "outputs": {
                    "raw_score": 0.0,
                    "is_missing": True,
                    "missing_reason": "No photographic evidence uploaded yet (scored neutrally at 0).",
                    "summary": "No image evidence attached; visual factor scored neutrally at 0.",
                    "evidence_refs": [ref_id],
                },
                "findings": [],
                "evidence_refs": [ref_id],
                "fallback_used": True,
            }

        settings = get_settings()
        sku = (product or {}).get("sku", "GEN-SKU")
        prod_name = (product or {}).get("name", "Product")
        expected_tokens = (product or {}).get("expected_ocr_tokens", [])
        ref_img_path = ensure_catalog_reference_image(
            Path(settings.CATALOG_IMG_DIR),
            sku,
            prod_name,
            expected_tokens,
        )

        best_analysis = None
        highest_mismatch_score = 0.0
        findings: list[dict[str, Any]] = []
        duplicate_hits: list[dict[str, Any]] = []
        ocr_discrepancies: list[str] = []

        for ev in evidence_docs:
            ev_cat = ev.get("evidence_category", "auto")
            ocr_enabled = bool((context.get("runtime_config") or {}).get("enable_ocr", True))
            # Prefer live disk re-analysis when file exists; otherwise use persisted CV metadata
            disk_path = Path(ev.get("storage_path", "")) if ev.get("storage_path") else None
            if disk_path and disk_path.exists():
                analysis = analyze_image_evidence(
                    disk_path,
                    reference_path=ref_img_path,
                    enable_ocr=ocr_enabled,
                    evidence_category=ev_cat,
                )
                # Refresh persisted OCR/CV metadata in MongoDB if previously missing or fallback
                db["evidence"].update_one(
                    {"evidence_id": ev["evidence_id"]},
                    {"$set": {"analysis": analysis}},
                )
            else:
                analysis = ev.get("analysis") or {}

            dups = find_duplicate_evidence(
                db,
                claim_id=claim_id,
                sha256_hex=ev.get("sha256") or analysis.get("sha256"),
                phash_hex=analysis.get("phash"),
            )
            duplicate_hits.extend(dups)

            phash_sim = analysis.get("phash_similarity_pct")
            hist_sim = analysis.get("histogram_similarity_pct")
            ocr_text = (analysis.get("ocr_text") or "").upper()
            ocr_meta = analysis.get("ocr_metadata") or {}
            doc_type = ocr_meta.get("detected_document_type", "general_evidence")

            score = 0.0
            # Receipts/invoices & shipping labels are text documents; avoid penalizing studio product-photo pHash distance on them
            is_document_image = doc_type in ("receipt_invoice", "shipping_label")
            if not is_document_image:
                if phash_sim is not None:
                    if phash_sim < 55.0:
                        score += 55.0
                    elif phash_sim < 72.0:
                        score += 38.0
                    elif phash_sim < 82.0:
                        score += 18.0

                if hist_sim is not None and hist_sim < 65.0:
                    score += 22.0

            if dups:
                score += 35.0

            # OCR cross-checks for product labels, invoices/receipts, and shipping labels
            if ocr_text:
                # 1. Product token check on product photos
                if not is_document_image and expected_tokens:
                    matched_tokens = [t for t in expected_tokens if t.upper() in ocr_text]
                    if not matched_tokens:
                        score += 15.0
                        ocr_discrepancies.append(f"Expected SKU/label token(s) {expected_tokens} not detected in OCR text.")

                # 2. Receipt/invoice order & amount check
                det_orders = [o.replace(" ", "").replace("_", "") for o in ocr_meta.get("detected_order_ids", [])]
                claim_ord = str(order.get("order_id") or claim.get("order_id") or "").upper().replace("-", "")
                if det_orders and claim_ord:
                    norm_det = [o.replace("-", "") for o in det_orders]
                    if claim_ord not in norm_det:
                        score += 30.0
                        ocr_discrepancies.append(
                            f"OCR extracted Order ID(s) {ocr_meta.get('detected_order_ids')} do not match claim order {claim.get('order_id')}."
                        )

                det_amounts = ocr_meta.get("detected_amounts_inr", [])
                order_val = float(order.get("order_value_inr") or 0.0)
                if is_document_image and det_amounts and order_val > 0:
                    if all(abs(a - order_val) / order_val > 0.20 for a in det_amounts):
                        score += 22.0
                        ocr_discrepancies.append(
                            f"OCR extracted INR amount(s) {det_amounts} differ >20% from order value ₹{order_val:,.0f}."
                        )

                # 3. Shipping label weight check
                det_weights = ocr_meta.get("detected_weights_grams", [])
                outbound_w = float(order.get("outbound_weight_grams") or 0.0)
                if doc_type == "shipping_label" and det_weights and outbound_w > 0:
                    if all(abs(w - outbound_w) / outbound_w > 0.45 for w in det_weights):
                        score += 25.0
                        ocr_discrepancies.append(
                            f"Shipping label OCR weight(s) {det_weights}g diverge >45% from outbound weight {outbound_w:.0f}g."
                        )

            # Synthetic/seeded mismatch hint from uploaded metadata (never penalizes missing EXIF!)
            if ev.get("simulated_mismatch_tag"):
                score = max(score, 68.0)

            score = round(min(100.0, score), 1)
            if score >= highest_mismatch_score:
                highest_mismatch_score = score
                best_analysis = analysis

        phash_val = (best_analysis or {}).get("phash_similarity_pct")
        ocr_status = (best_analysis or {}).get("ocr_status", "unavailable")
        best_ocr_meta = (best_analysis or {}).get("ocr_metadata") or {}

        if duplicate_hits:
            dup_claims = sorted({d["claim_id"] for d in duplicate_hits})
            findings.append({
                "finding_id": "FND-VE-DUP",
                "classification": "OBSERVED",
                "description": (
                    f"Submitted image hash matches prior evidence on claim(s): {', '.join(dup_claims)} "
                    f"({duplicate_hits[0]['match_type']}, distance={duplicate_hits[0]['hamming_distance']})."
                ),
                "source_ref": ref_id,
                "confidence": 0.94,
            })

        for idx, disc in enumerate(ocr_discrepancies, start=1):
            findings.append({
                "finding_id": f"FND-VE-OCR-{idx:02d}",
                "classification": "OBSERVED",
                "description": disc,
                "source_ref": ref_id,
                "confidence": 0.84,
            })

        if highest_mismatch_score >= 55.0:
            findings.append({
                "finding_id": "FND-VE-01",
                "classification": "INFERRED",
                "description": (
                    f"Submitted image shows {phash_val if phash_val is not None else 'low'}% perceptual hash similarity "
                    f"to catalog reference {sku} (OCR: {ocr_status}, {best_ocr_meta.get('ocr_word_count', 0)} words). "
                    "Supporting visual signal only; does not prove item swap or damage intent."
                ),
                "source_ref": ref_id,
                "confidence": 0.76,
            })
        else:
            findings.append({
                "finding_id": "FND-VE-01",
                "classification": "OBSERVED",
                "description": (
                    f"Submitted evidence ({len(evidence_docs)} file(s)) analyzed; pHash similarity "
                    f"{phash_val if phash_val is not None else 'N/A'}%, OCR {ocr_status} "
                    f"({best_ocr_meta.get('ocr_word_count', 0)} words, doc_type={best_ocr_meta.get('detected_document_type', 'unknown')}). "
                    "EXIF presence not penalized."
                ),
                "source_ref": ref_id,
                "confidence": 0.82,
            })

        return {
            "status": "completed",
            "inputs_summary": {
                "claim_id": claim_id,
                "evidence_count": len(evidence_docs),
                "catalog_sku": sku,
                "ocr_status": ocr_status,
                "ocr_quality": best_ocr_meta.get("ocr_quality", "unknown"),
            },
            "outputs": {
                "raw_score": highest_mismatch_score,
                "is_missing": False,
                "phash_similarity_pct": phash_val,
                "histogram_similarity_pct": (best_analysis or {}).get("histogram_similarity_pct"),
                "ocr_status": ocr_status,
                "ocr_text": (best_analysis or {}).get("ocr_text", ""),
                "ocr_metadata": best_ocr_meta,
                "exif_policy_note": "Missing EXIF metadata scored neutrally at 0.",
                "summary": findings[0]["description"],
                "evidence_refs": [ref_id] + [e["evidence_id"] for e in evidence_docs],
            },
            "findings": findings,
            "evidence_refs": [ref_id] + [e["evidence_id"] for e in evidence_docs],
        }
