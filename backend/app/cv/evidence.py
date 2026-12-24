import hashlib
import io
import logging
import re
import shutil
from pathlib import Path
from typing import Any
import cv2
import imagehash
import numpy as np
from PIL import Image, ImageDraw, ImageOps, ExifTags, UnidentifiedImageError
import pytesseract
from pytesseract import Output
from app.core.config import get_settings

logger = logging.getLogger("return_shield_ai.cv")

SUPPORTED_IMAGE_FORMATS: dict[str, str] = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
    "BMP": "image/bmp",
}


def validate_and_inspect_image_bytes(
    raw: bytes,
    max_upload_mb: int = 10,
    *,
    allowed_formats: set[str] | None = None,
    min_dimension: int = 8,
    max_dimension: int = 10000,
    max_pixels: int = 40_000_000,
) -> tuple[str, str, int, int]:
    """
    Validate raw uploaded bytes by inspecting actual binary image structure via Pillow
    rather than trusting filename extensions or client-supplied Content-Type headers.
    Returns (format_name, canonical_mime, width, height) or raises ValueError/OverflowError.
    """
    if not raw:
        raise ValueError("Uploaded image file is empty.")
    max_bytes = max(1, int(max_upload_mb)) * 1024 * 1024
    if len(raw) > max_bytes:
        raise OverflowError(f"File exceeds maximum size of {max_upload_mb} MB.")

    permitted = allowed_formats or set(SUPPORTED_IMAGE_FORMATS.keys())

    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = (probe.format or "").upper()
            probe.verify()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(f"Uploaded file is not a valid or readable image ({type(exc).__name__}).") from exc

    if fmt not in SUPPORTED_IMAGE_FORMATS or fmt not in permitted:
        allowed_label = ", ".join(sorted(permitted))
        raise ValueError(
            f"Unsupported actual image format '{fmt or 'unknown'}'. Allowed: {allowed_label}."
        )

    try:
        with Image.open(io.BytesIO(raw)) as full_img:
            width, height = full_img.size
            if width < min_dimension or height < min_dimension:
                raise ValueError(
                    f"Image dimensions ({width}x{height}) are too small (minimum {min_dimension}x{min_dimension})."
                )
            if width > max_dimension or height > max_dimension or (width * height) > max_pixels:
                raise OverflowError(
                    f"Image dimensions ({width}x{height}) exceed safety limit ({max_dimension}px max side / {max_pixels:,} pixels)."
                )
            full_img.load()
    except (OverflowError, ValueError):
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError(f"Uploaded image appears corrupted or truncated ({type(exc).__name__}).") from exc

    return fmt, SUPPORTED_IMAGE_FORMATS[fmt], int(width), int(height)

DEFAULT_WINDOWS_TESSERACT_PATHS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]


def resolve_tesseract_cmd() -> str | None:
    """Locate and configure the Tesseract executable reliably across environments."""
    settings = get_settings()
    configured = (settings.TESSERACT_CMD or "").strip()
    if configured and Path(configured).is_file():
        pytesseract.pytesseract.tesseract_cmd = configured
        return configured

    on_path = shutil.which("tesseract")
    if on_path:
        pytesseract.pytesseract.tesseract_cmd = on_path
        return on_path

    for candidate in DEFAULT_WINDOWS_TESSERACT_PATHS:
        if Path(candidate).is_file():
            pytesseract.pytesseract.tesseract_cmd = candidate
            return candidate

    return None


def is_tesseract_available() -> bool:
    return resolve_tesseract_cmd() is not None


def get_tesseract_version() -> str | None:
    cmd = resolve_tesseract_cmd()
    if not cmd:
        return None
    try:
        return str(pytesseract.get_tesseract_version())
    except Exception as exc:
        logger.warning("Failed querying Tesseract version at %s: %s", cmd, exc)
        return None


def _preprocess_for_ocr(cv_img: np.ndarray) -> tuple[np.ndarray, list[str]]:
    """
    Prepare receipts, invoices, shipping labels, and product photos for Tesseract OCR:
    - Upscale low-resolution images
    - Grayscale conversion & CLAHE contrast enhancement
    - Bilateral denoising + mild unsharp masking for blurry photos
    - Otsu binary thresholding
    """
    steps: list[str] = []
    h, w = cv_img.shape[:2]

    # Upscale smaller images so small receipt/label characters are legible
    if min(h, w) < 900:
        scale = min(2.5, 900.0 / max(1, min(h, w)))
        cv_img = cv2.resize(cv_img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        steps.append(f"upscale_{scale:.1f}x")

    gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY) if len(cv_img.shape) == 3 else cv_img
    steps.append("grayscale")

    # Contrast Limited Adaptive Histogram Equalization (helps faded thermal receipts / uneven lighting)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    steps.append("clahe_contrast")

    # Denoise while preserving character edges, then gently sharpen if blurry
    lap_var = float(cv2.Laplacian(enhanced, cv2.CV_64F).var())
    denoised = cv2.bilateralFilter(enhanced, d=5, sigmaColor=50, sigmaSpace=50)
    steps.append("bilateral_denoise")

    if lap_var < 180.0:
        blurred = cv2.GaussianBlur(denoised, (0, 0), sigmaX=1.5)
        denoised = cv2.addWeighted(denoised, 1.5, blurred, -0.5, 0)
        steps.append("unsharp_blur_recovery")

    _, binary = cv2.threshold(denoised, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    steps.append("otsu_threshold")
    return binary, steps


def _run_tesseract_candidate(img_arr: np.ndarray) -> tuple[str, float, int]:
    """Run Tesseract image_to_data and return (text, mean_confidence, word_count)."""
    data = pytesseract.image_to_data(
        img_arr,
        lang="eng",
        config="--oem 3 --psm 6",
        output_type=Output.DICT,
    )
    words: list[str] = []
    confs: list[float] = []
    n = len(data.get("text", []))
    for i in range(n):
        txt = (data["text"][i] or "").strip()
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = -1.0
        if txt and conf >= 0:
            words.append(txt)
            confs.append(conf)

    # Reconstruct clean text preserving line structure via image_to_string fallback if words exist
    joined_text = pytesseract.image_to_string(img_arr, lang="eng", config="--oem 3 --psm 6").strip()
    if not joined_text and words:
        joined_text = " ".join(words)
    mean_conf = round(sum(confs) / len(confs), 1) if confs else 0.0
    return joined_text, mean_conf, len(words)


def _rotate_bound_white(img_arr: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate image around its center without clipping corners, padding background with white."""
    h, w = img_arr.shape[:2]
    cx, cy = w / 2.0, h / 2.0
    mat = cv2.getRotationMatrix2D((cx, cy), angle_deg, 1.0)
    cos = abs(mat[0, 0])
    sin = abs(mat[0, 1])
    new_w = int((h * sin) + (w * cos))
    new_h = int((h * cos) + (w * sin))
    mat[0, 2] += (new_w / 2.0) - cx
    mat[1, 2] += (new_h / 2.0) - cy
    border_val = 255 if len(img_arr.shape) == 2 else (255, 255, 255)
    return cv2.warpAffine(img_arr, mat, (new_w, new_h), flags=cv2.INTER_CUBIC, borderValue=border_val)


def _alnum_count(text: str) -> int:
    return sum(1 for ch in text if ch.isalnum())


def extract_ocr_metadata(text: str, evidence_category: str = "auto") -> dict[str, Any]:
    """Parse structured fields for receipts, invoices, shipping labels, and product evidence."""
    upper = text.upper()

    order_ids = sorted(set(re.findall(r"\bORD[-_\s]?\d{3,8}\b", upper)))
    claim_ids = sorted(set(re.findall(r"\bCLM[-_\s]?\d{3,8}\b", upper)))
    skus = sorted(set(re.findall(r"\b(?:WH|CAM|KB|SW|SHOE|DOCK|EB|APPL)-[A-Z0-9]{2,10}\b", upper)))

    # Monetary amounts (INR / Rs / ₹)
    amount_matches = re.findall(r"(?:INR|RS\.?|₹)\s*([0-9][0-9,]*(?:\.\d{1,2})?)", upper)
    detected_amounts: list[float] = []
    for m in amount_matches:
        try:
            detected_amounts.append(float(m.replace(",", "")))
        except ValueError:
            pass

    # Package weights (e.g., 380g, 1.18 kg)
    weight_matches = re.findall(r"\b(\d+(?:\.\d+)?)\s*(KG|G|GRAMS)\b", upper)
    detected_weights_grams: list[float] = []
    for val_s, unit in weight_matches:
        try:
            val = float(val_s)
            detected_weights_grams.append(round(val * 1000.0 if unit == "KG" else val, 1))
        except ValueError:
            pass

    # Serial / IMEI / Batch / AWB tokens
    serial_matches = re.findall(
        r"(?:SERIAL|S/N|SN|IMEI|BATCH|AWB|TRACKING)\s*[:#-]?\s*([A-Z0-9-]{4,24})",
        upper,
    )

    # Document type classification
    if evidence_category != "auto":
        doc_type = evidence_category
    elif any(k in upper for k in ("AWB", "TRACKING", "COURIER", "SHIP TO", "DISPATCH", "PIN")):
        doc_type = "shipping_label"
    elif any(k in upper for k in ("INVOICE", "RECEIPT", "GSTIN", "TAX", "TOTAL", "SUBTOTAL", "PAID")):
        doc_type = "receipt_invoice"
    elif skus or serial_matches or any(k in upper for k in ("MODEL", "SKU", "OEM", "WARRANTY")):
        doc_type = "product_evidence"
    elif _alnum_count(text) == 0:
        doc_type = "unreadable_or_no_text"
    else:
        doc_type = "general_evidence"

    return {
        "detected_document_type": doc_type,
        "detected_order_ids": order_ids,
        "detected_claim_ids": claim_ids,
        "detected_skus": skus,
        "detected_amounts_inr": sorted(set(detected_amounts)),
        "detected_weights_grams": sorted(set(detected_weights_grams)),
        "detected_serials": sorted(set(serial_matches)),
    }


def _run_ocr_pipeline(file_path: Path, cv_img: np.ndarray | None, evidence_category: str = "auto") -> dict[str, Any]:
    cmd = resolve_tesseract_cmd()
    if not cmd:
        logger.warning("Tesseract executable not found; using fallback mode for %s", file_path.name)
        return {
            "ocr_available": False,
            "ocr_status": "tesseract_unavailable_fallback",
            "ocr_text": "",
            "ocr_metadata": {
                "tesseract_cmd": None,
                "tesseract_version": None,
                "ocr_quality": "unavailable",
                "ocr_word_count": 0,
                "ocr_mean_confidence": 0.0,
                "ocr_rotation_corrected_deg": 0,
                "ocr_preprocessing_applied": [],
                **extract_ocr_metadata("", evidence_category=evidence_category),
            },
        }

    version = get_tesseract_version()
    if cv_img is None or cv_img.size == 0:
        logger.warning("OpenCV could not decode %s for OCR preprocessing", file_path.name)
        return {
            "ocr_available": True,
            "ocr_status": "ocr_unreadable_image",
            "ocr_text": "",
            "ocr_metadata": {
                "tesseract_cmd": cmd,
                "tesseract_version": version,
                "ocr_quality": "unreadable",
                "ocr_word_count": 0,
                "ocr_mean_confidence": 0.0,
                "ocr_rotation_corrected_deg": 0,
                "ocr_preprocessing_applied": [],
                **extract_ocr_metadata("", evidence_category=evidence_category),
            },
        }

    try:
        # Respect EXIF orientation first via Pillow, then convert to BGR ndarray
        with Image.open(file_path) as pil_src:
            oriented = ImageOps.exif_transpose(pil_src).convert("RGB")
            oriented_bgr = cv2.cvtColor(np.array(oriented), cv2.COLOR_RGB2BGR)

        preprocessed, prep_steps = _preprocess_for_ocr(oriented_bgr)

        # Evaluate 0-degree preprocessed + raw grayscale; pick stronger result
        best_text, best_conf, best_words = _run_tesseract_candidate(preprocessed)
        best_rot = 0

        # Check 90/270/180 cardinal orientations whenever initial 0-degree OCR is sparse or low-confidence
        # (prevents sideways garbage characters from skipping cardinal orientation checks).
        best_alnum = _alnum_count(best_text)
        best_quality = best_conf * min(40, best_alnum)
        if best_alnum < 24 or best_conf < 65.0:
            for deg, rot_code in (
                (90, cv2.ROTATE_90_CLOCKWISE),
                (270, cv2.ROTATE_90_COUNTERCLOCKWISE),
                (180, cv2.ROTATE_180),
            ):
                rotated = cv2.rotate(preprocessed, rot_code)
                cand_text, cand_conf, cand_words = _run_tesseract_candidate(rotated)
                cand_alnum = _alnum_count(cand_text)
                cand_quality = cand_conf * min(40, cand_alnum)
                if cand_alnum >= 6 and (
                    best_alnum < 6
                    or (cand_quality > best_quality * 1.15 and cand_conf >= 30.0)
                    or (cand_alnum >= best_alnum and cand_conf > best_conf + 15.0)
                ):
                    best_text, best_conf, best_words = cand_text, cand_conf, cand_words
                    best_alnum, best_quality = cand_alnum, cand_quality
                    best_rot = deg

        # If text is still sparse or low-confidence, test bounded non-cardinal deskew angles (e.g. tilted smartphone photos)
        if _alnum_count(best_text) < 20 or best_conf < 65.0:
            best_quality = best_conf * min(40, _alnum_count(best_text))
            for skew_deg in (-45, 45, -30, 30, -15, 15):
                deskewed = _rotate_bound_white(preprocessed, float(skew_deg))
                cand_text, cand_conf, cand_words = _run_tesseract_candidate(deskewed)
                cand_alnum = _alnum_count(cand_text)
                cand_quality = cand_conf * min(40, cand_alnum)
                if cand_alnum >= 6 and (
                    cand_quality > best_quality * 1.15
                    or cand_alnum > _alnum_count(best_text) + 6
                    or cand_conf > best_conf + 15.0
                ):
                    best_text, best_conf, best_words = cand_text, cand_conf, cand_words
                    best_quality = cand_quality
                    best_rot = skew_deg
                    if "non_cardinal_deskew" not in prep_steps:
                        prep_steps.append("non_cardinal_deskew")

        # Also check unthresholded grayscale at best rotation if binary threshold dropped thin text
        if _alnum_count(best_text) < 6:
            gray_fallback = cv2.cvtColor(oriented_bgr, cv2.COLOR_BGR2GRAY)
            raw_text, raw_conf, raw_words = _run_tesseract_candidate(gray_fallback)
            if _alnum_count(raw_text) > _alnum_count(best_text):
                best_text, best_conf, best_words = raw_text, raw_conf, raw_words
                prep_steps.append("raw_grayscale_fallback")

        alnum_len = _alnum_count(best_text)
        if alnum_len == 0:
            ocr_quality = "unreadable_or_no_text"
            status_str = "tesseract_executed_no_text"
        elif best_conf < 45.0:
            ocr_quality = "low_confidence"
            status_str = "tesseract_executed_low_confidence"
        else:
            ocr_quality = "good"
            status_str = "tesseract_executed"

        parsed_fields = extract_ocr_metadata(best_text, evidence_category=evidence_category)
        logger.info(
            "OCR %s on %s: words=%d conf=%.1f rot=%d doc_type=%s",
            status_str,
            file_path.name,
            best_words,
            best_conf,
            best_rot,
            parsed_fields["detected_document_type"],
        )

        return {
            "ocr_available": True,
            "ocr_status": status_str,
            "ocr_text": best_text,
            "ocr_metadata": {
                "tesseract_cmd": cmd,
                "tesseract_version": version,
                "ocr_quality": ocr_quality,
                "ocr_word_count": best_words,
                "ocr_mean_confidence": best_conf,
                "ocr_rotation_corrected_deg": best_rot,
                "ocr_preprocessing_applied": prep_steps,
                **parsed_fields,
            },
        }
    except Exception as exc:
        logger.exception("Tesseract OCR failed on %s: %s", file_path.name, exc)
        return {
            "ocr_available": True,
            "ocr_status": f"tesseract_error: {exc}",
            "ocr_text": "",
            "ocr_metadata": {
                "tesseract_cmd": cmd,
                "tesseract_version": version,
                "ocr_quality": "error",
                "ocr_word_count": 0,
                "ocr_mean_confidence": 0.0,
                "ocr_rotation_corrected_deg": 0,
                "ocr_preprocessing_applied": [],
                **extract_ocr_metadata("", evidence_category=evidence_category),
            },
        }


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
    evidence_category: str = "auto",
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

    if enable_ocr:
        ocr_res = _run_ocr_pipeline(file_path, cv_img, evidence_category=evidence_category)
    else:
        ocr_res = {
            "ocr_available": is_tesseract_available(),
            "ocr_status": "disabled",
            "ocr_text": "",
            "ocr_metadata": {
                "tesseract_cmd": resolve_tesseract_cmd(),
                "tesseract_version": get_tesseract_version(),
                "ocr_quality": "disabled",
                "ocr_word_count": 0,
                "ocr_mean_confidence": 0.0,
                "ocr_rotation_corrected_deg": 0,
                "ocr_preprocessing_applied": [],
                **extract_ocr_metadata("", evidence_category=evidence_category),
            },
        }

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
        "ocr_available": ocr_res["ocr_available"],
        "ocr_status": ocr_res["ocr_status"],
        "ocr_text": ocr_res["ocr_text"],
        "ocr_metadata": ocr_res["ocr_metadata"],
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
