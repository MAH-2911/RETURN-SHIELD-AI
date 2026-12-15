import hashlib
import shutil
from pathlib import Path
from typing import Any
import cv2
import imagehash
import numpy as np
from PIL import Image, ImageDraw, ExifTags
import pytesseract


def is_tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def ensure_catalog_reference_image(catalog_dir: Path, sku: str, product_name: str, expected_tokens: list[str] | None = None) -> Path:
    """Create a deterministic synthetic studio reference image if none exists on disk."""
    catalog_dir.mkdir(parents=True, exist_ok=True)
    ref_path = catalog_dir / f"{sku}_ref.png"
    if ref_path.exists():
        return ref_path

    img = Image.new("RGB", (640, 480), color=(247, 248, 250))
    draw = ImageDraw.Draw(img)
    # Draw clean product studio bounding geometry & label
    draw.rectangle([90, 70, 550, 410], outline=(49, 95, 145), width=4, fill=(255, 255, 255))
    draw.ellipse([210, 120, 430, 340], outline=(32, 40, 51), width=6, fill=(235, 240, 247))
    draw.rectangle([260, 170, 380, 290], fill=(49, 95, 145))
    label = f"SKU: {sku} | {product_name[:28]}"
    draw.text((115, 85), label, fill=(32, 40, 51))
    if expected_tokens:
        draw.text((115, 375), " ".join(expected_tokens[:3]), fill=(90, 99, 112))
    img.save(ref_path, format="PNG")
    return ref_path


def analyze_image_evidence(
    file_path: Path,
    reference_path: Path | None = None,
    enable_ocr: bool = True,
) -> dict[str, Any]:
    raw_bytes = file_path.read_bytes()
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()

    with Image.open(file_path) as pil_img:
        width, height = pil_img.size
        img_format = pil_img.format or file_path.suffix.upper().lstrip(".")
        rgb_img = pil_img.convert("RGB")

        # Extract safe EXIF tags — MISSING EXIF MUST NOT INCREASE RISK
        exif_data: dict[str, str] = {}
        raw_exif = pil_img.getexif()
        if raw_exif:
            for tag_id, val in raw_exif.items():
                tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                if tag_name in ("Make", "Model", "Software", "DateTime", "Orientation"):
                    exif_data[tag_name] = str(val)[:80]

        phash_val = str(imagehash.phash(rgb_img))
        dhash_val = str(imagehash.dhash(rgb_img))
        ahash_val = str(imagehash.average_hash(rgb_img))

    # OpenCV quality & histogram metrics
    cv_img = cv2.imread(str(file_path))
    sharpness_score = 0.0
    if cv_img is not None:
        gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        sharpness_score = round(min(1.0, lap_var / 500.0), 2)

    phash_similarity_pct: float | None = None
    histogram_similarity_pct: float | None = None
    diff_regions: list[str] = []

    if reference_path and reference_path.exists():
        with Image.open(reference_path) as ref_pil:
            ref_rgb = ref_pil.convert("RGB")
            ref_phash = imagehash.phash(ref_rgb)
            cur_phash = imagehash.hex_to_hash(phash_val)
            hamming_dist = cur_phash - ref_phash
            phash_similarity_pct = round(max(0.0, (1.0 - (hamming_dist / 64.0)) * 100.0), 1)

        ref_cv = cv2.imread(str(reference_path))
        if cv_img is not None and ref_cv is not None:
            h1 = cv2.calcHist([cv_img], [0, 1, 2], None, [8, 8, 8], [0, 256, 0, 256, 0, 256])
            h2 = cv2.calcHist([ref_cv], [0, 1, 2], None, [8, 8, 8], [0, 256, 0, 256, 0, 256])
            cv2.normalize(h1, h1)
            cv2.normalize(h2, h2)
            corr = float(cv2.compareHist(h1, h2, cv2.HISTCMP_CORREL))
            histogram_similarity_pct = round(max(0.0, min(100.0, ((corr + 1.0) / 2.0) * 100.0)), 1)

            # Spatial diff quadrant check
            resized_cur = cv2.resize(cv_img, (256, 256))
            resized_ref = cv2.resize(ref_cv, (256, 256))
            abs_diff = cv2.absdiff(resized_cur, resized_ref)
            mean_diff = float(np.mean(abs_diff))
            if mean_diff > 35:
                diff_regions.append("Substantial color/geometry variance vs catalog reference frame")

    ocr_text = ""
    ocr_available = False
    ocr_status = "disabled"
    if enable_ocr:
        if is_tesseract_available():
            try:
                with Image.open(file_path) as ocr_img:
                    ocr_text = pytesseract.image_to_string(ocr_img.convert("RGB")).strip()
                ocr_available = True
                ocr_status = "tesseract_executed"
            except Exception as exc:
                ocr_status = f"tesseract_error: {exc}"
        else:
            ocr_status = "tesseract_unavailable_fallback"

    return {
        "sha256": sha256_hex,
        "file_size_bytes": len(raw_bytes),
        "width": width,
        "height": height,
        "format": img_format,
        "sharpness_score": sharpness_score,
        "exif_present": len(exif_data) > 0,
        "exif_metadata": exif_data,
        "exif_policy_note": "Missing or stripped EXIF metadata is treated neutrally (0 risk penalty).",
        "phash": phash_val,
        "dhash": dhash_val,
        "ahash": ahash_val,
        "phash_similarity_pct": phash_similarity_pct,
        "histogram_similarity_pct": histogram_similarity_pct,
        "diff_regions": diff_regions,
        "ocr_available": ocr_available,
        "ocr_status": ocr_status,
        "ocr_text": ocr_text,
        "evidentiary_disclaimer": (
            "Perceptual hashing, histogram similarity, and OCR provide supporting signals only. "
            "They do not independently prove physical product identity, deliberate damage, or empty-box claims."
        ),
    }


def find_duplicate_evidence(
    db: Any,
    claim_id: str,
    sha256_hex: str | None,
    phash_hex: str | None,
    phash_threshold: int = 5,
) -> list[dict[str, Any]]:
    """Detect exact SHA-256 or near-duplicate perceptual-hash images reused across other claims."""
    matches: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    if sha256_hex:
        for other in db["evidence"].find(
            {"claim_id": {"$ne": claim_id}, "sha256": sha256_hex},
            {"evidence_id": 1, "claim_id": 1, "filename": 1},
        ):
            ev_id = other["evidence_id"]
            seen_ids.add(ev_id)
            matches.append({
                "evidence_id": ev_id,
                "claim_id": other["claim_id"],
                "filename": other.get("filename", ""),
                "match_type": "exact_sha256",
                "hamming_distance": 0,
            })

    if phash_hex:
        try:
            target_hash = imagehash.hex_to_hash(phash_hex)
            for other in db["evidence"].find(
                {"claim_id": {"$ne": claim_id}},
                {"evidence_id": 1, "claim_id": 1, "filename": 1, "analysis.phash": 1},
            ):
                ev_id = other["evidence_id"]
                if ev_id in seen_ids:
                    continue
                other_phash = (other.get("analysis") or {}).get("phash")
                if not other_phash:
                    continue
                dist = int(target_hash - imagehash.hex_to_hash(other_phash))
                if dist <= phash_threshold:
                    matches.append({
                        "evidence_id": ev_id,
                        "claim_id": other["claim_id"],
                        "filename": other.get("filename", ""),
                        "match_type": "near_duplicate_phash",
                        "hamming_distance": dist,
                    })
        except Exception:
            pass

    return matches
