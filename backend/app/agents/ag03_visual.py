from pathlib import Path
from typing import Any
from app.agents.base import BaseSpecialistAgent
from app.core.config import get_settings
from app.cv.evidence import analyze_image_evidence, ensure_catalog_reference_image


class VisualEvidenceAgent(BaseSpecialistAgent):
    agent_code = "AG-03"
    agent_name = "Visual Evidence Agent"
    tools_used = ["phash_compare", "opencv_histogram_diff", "tesseract_ocr_adapter"]

    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        db = context["db"]
        claim = context["claim"]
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

        for ev in evidence_docs:
            # Prefer live disk re-analysis when file exists; otherwise use persisted CV metadata
            disk_path = Path(ev.get("storage_path", "")) if ev.get("storage_path") else None
            if disk_path and disk_path.exists():
                analysis = analyze_image_evidence(disk_path, reference_path=ref_img_path, enable_ocr=True)
            else:
                analysis = ev.get("analysis") or {}

            phash_sim = analysis.get("phash_similarity_pct")
            hist_sim = analysis.get("histogram_similarity_pct")
            ocr_text = (analysis.get("ocr_text") or "").upper()

            score = 0.0
            if phash_sim is not None:
                if phash_sim < 55.0:
                    score += 55.0
                elif phash_sim < 72.0:
                    score += 38.0
                elif phash_sim < 82.0:
                    score += 18.0

            if hist_sim is not None and hist_sim < 65.0:
                score += 22.0

            # Check expected OCR tokens only if OCR actually extracted text
            if ocr_text and expected_tokens:
                matched_tokens = [t for t in expected_tokens if t.upper() in ocr_text]
                if not matched_tokens:
                    score += 15.0

            # Synthetic/seeded mismatch hint from uploaded metadata (never penalizes missing EXIF!)
            if ev.get("simulated_mismatch_tag"):
                score = max(score, 68.0)

            score = round(min(100.0, score), 1)
            if score >= highest_mismatch_score:
                highest_mismatch_score = score
                best_analysis = analysis

        phash_val = (best_analysis or {}).get("phash_similarity_pct")
        ocr_status = (best_analysis or {}).get("ocr_status", "unavailable")

        if highest_mismatch_score >= 55.0:
            findings.append({
                "finding_id": "FND-VE-01",
                "classification": "INFERRED",
                "description": (
                    f"Submitted image shows {phash_val if phash_val is not None else 'low'}% perceptual hash similarity "
                    f"to catalog reference {sku}. Supporting visual signal only; does not prove item swap or damage intent."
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
                    f"{phash_val if phash_val is not None else 'N/A'}%. EXIF presence not penalized."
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
            },
            "outputs": {
                "raw_score": highest_mismatch_score,
                "is_missing": False,
                "phash_similarity_pct": phash_val,
                "histogram_similarity_pct": (best_analysis or {}).get("histogram_similarity_pct"),
                "ocr_status": ocr_status,
                "ocr_text": (best_analysis or {}).get("ocr_text", ""),
                "exif_policy_note": "Missing EXIF metadata scored neutrally at 0.",
                "summary": findings[0]["description"],
                "evidence_refs": [ref_id] + [e["evidence_id"] for e in evidence_docs],
            },
            "findings": findings,
            "evidence_refs": [ref_id] + [e["evidence_id"] for e in evidence_docs],
        }
