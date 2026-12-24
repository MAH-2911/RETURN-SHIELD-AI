from datetime import datetime, timedelta, timezone
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import shutil
from typing import Any
from uuid import uuid4
import zipfile
from fastapi import HTTPException, status
from PIL import Image, ImageDraw
from app.core.config import get_settings
from app.cv.evidence import validate_and_inspect_image_bytes

MAX_ZIP_ARCHIVE_BYTES = 50 * 1024 * 1024  # 50 MB max compressed ZIP upload
MAX_ZIP_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MB max total extracted payload
MAX_ZIP_ENTRY_COUNT = 1000
MAX_COMPRESSION_RATIO = 100.0
MAX_IMAGES_PER_CLAIM = 5
ALLOWED_ZIP_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
EXT_FOR_ZIP_FORMAT = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


def get_preview_staging_root() -> Path:
    settings = get_settings()
    root = Path(settings.UPLOAD_DIR) / "_bulk_previews"
    root.mkdir(parents=True, exist_ok=True)
    return root


def cleanup_preview_staging(preview_id: str) -> None:
    if not preview_id or "/" in preview_id or "\\" in preview_id or ".." in preview_id:
        return
    target = get_preview_staging_root() / preview_id
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)


def prune_expired_preview_staging(max_age_minutes: int = 35) -> None:
    root = get_preview_staging_root()
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=max_age_minutes)).timestamp()
    try:
        for child in root.iterdir():
            if child.is_dir():
                try:
                    if child.stat().st_mtime < cutoff:
                        shutil.rmtree(child, ignore_errors=True)
                except OSError:
                    pass
    except OSError:
        pass


def _validate_zip_member_path(raw_name: str) -> PurePosixPath:
    if not raw_name or "\x00" in raw_name or "\\" in raw_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsafe ZIP entry path rejected: '{raw_name}'.",
        )
    if raw_name.startswith("/") or (len(raw_name) >= 2 and raw_name[1] == ":"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Absolute path inside ZIP rejected: '{raw_name}'.",
        )
    posix = PurePosixPath(raw_name)
    if ".." in posix.parts or "." in posix.parts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Path traversal sequence rejected in ZIP entry: '{raw_name}'.",
        )
    return posix


def _read_bounded_zip_entry(zf: zipfile.ZipFile, info: zipfile.ZipInfo, remaining_budget: int) -> bytes:
    """Decompress entry while enforcing compression ratio & byte budget regardless of header claims."""
    if info.file_size > remaining_budget:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="ZIP archive uncompressed payload exceeds 100 MB safety limit.",
        )
    if info.compress_size > 0 and info.file_size > 1024 * 1024:
        ratio = info.file_size / float(info.compress_size)
        if ratio > MAX_COMPRESSION_RATIO:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Suspicious compression ratio detected on '{info.filename}' (ZIP bomb protection).",
            )
    chunks: list[bytes] = []
    total_read = 0
    with zf.open(info, "r") as stream:
        while True:
            chunk = stream.read(min(65536, remaining_budget - total_read + 1))
            if not chunk:
                break
            total_read += len(chunk)
            if total_read > remaining_budget:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="ZIP archive uncompressed size exceeded 100 MB limit during extraction.",
                )
            chunks.append(chunk)
    raw = b"".join(chunks)
    if info.compress_size > 0 and len(raw) > 1024 * 1024:
        if (len(raw) / float(info.compress_size)) > MAX_COMPRESSION_RATIO:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Suspicious decompressed ratio on '{info.filename}' (ZIP bomb protection).",
            )
    return raw


def extract_and_validate_zip_package(
    raw_zip: bytes,
    *,
    preview_id: str,
) -> dict[str, Any]:
    """
    Validate ZIP container safety, extract the single Excel workbook, and inspect every image
    inside evidence/ using Pillow + SHA-256 + dimension checks.
    """
    if not raw_zip:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded ZIP file is empty.")
    if len(raw_zip) > MAX_ZIP_ARCHIVE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="ZIP archive exceeds the 50 MB compressed upload limit.",
        )
    if raw_zip[:4] not in (b"PK\x03\x04", b"PK\x05\x06"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid ZIP signature: uploaded file is not a valid ZIP package.",
        )

    prune_expired_preview_staging()
    settings = get_settings()

    try:
        zf_ctx = zipfile.ZipFile(io.BytesIO(raw_zip), "r")
    except zipfile.BadZipFile:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Corrupted or unreadable ZIP archive.")

    workbook_bytes: bytes | None = None
    workbook_name: str | None = None
    workbook_candidates: list[str] = []

    evidence_entries: dict[str, dict[str, Any]] = {}
    duplicate_archive_filenames: set[str] = set()
    evidence_sha256_seen: dict[str, list[str]] = {}
    invalid_archive_images: list[dict[str, str]] = []
    remaining_budget = MAX_ZIP_UNCOMPRESSED_BYTES

    stage_dir = get_preview_staging_root() / preview_id
    stage_dir.mkdir(parents=True, exist_ok=True)

    try:
        with zf_ctx as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRY_COUNT:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"ZIP archive contains {len(infos)} entries (max {MAX_ZIP_ENTRY_COUNT}).",
                )

            parsed_entries: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
            for info in infos:
                # Reject symlinks cleanly
                posix_mode = (info.external_attr >> 16) & 0o170000
                if posix_mode == 0o120000:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Symbolic links inside ZIP packages are forbidden ('{info.filename}').",
                    )
                posix = _validate_zip_member_path(info.filename)
                if info.is_dir():
                    continue
                if posix.parts and posix.parts[0] == "__MACOSX":
                    continue
                if posix.name.startswith("."):
                    continue
                parsed_entries.append((info, posix))

            # If user zipped a single parent folder (e.g., pkg/return_claims.xlsx + pkg/evidence/...),
            # unwrap that single top-level wrapper folder safely without relaxing evidence/ depth rules.
            strip_wrapper = False
            if parsed_entries and all(
                len(p.parts) >= 2 and p.parts[0].lower() != "evidence"
                for _, p in parsed_entries
            ):
                top_roots = {p.parts[0] for _, p in parsed_entries}
                if len(top_roots) == 1:
                    strip_wrapper = True

            seen_raw_paths: set[str] = set()
            for info, raw_posix in parsed_entries:
                posix = PurePosixPath(*raw_posix.parts[1:]) if strip_wrapper else raw_posix

                norm_path = str(posix)
                if norm_path in seen_raw_paths:
                    duplicate_archive_filenames.add(posix.name)
                seen_raw_paths.add(norm_path)

                lower_name = posix.name.lower()
                if lower_name.endswith(".xlsm") or lower_name.endswith(".xlsb"):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Macro-enabled spreadsheet '{posix.name}' is blocked.",
                    )

                if lower_name.endswith(".xlsx") and len(posix.parts) == 1:
                    raw_xlsx = _read_bounded_zip_entry(zf, info, remaining_budget)
                    remaining_budget -= len(raw_xlsx)
                    workbook_candidates.append(norm_path)
                    workbook_bytes = raw_xlsx
                    workbook_name = posix.name
                    continue

                # Expect evidence files inside evidence/<filename>
                if len(posix.parts) == 2 and posix.parts[0].lower() == "evidence":
                    img_filename = posix.name
                    if img_filename in evidence_entries:
                        duplicate_archive_filenames.add(img_filename)
                        continue
                    # Case-insensitive ambiguity check inside evidence/
                    if any(k.lower() == img_filename.lower() and k != img_filename for k in evidence_entries):
                        duplicate_archive_filenames.add(img_filename)

                    img_bytes = _read_bounded_zip_entry(zf, info, remaining_budget)
                    remaining_budget -= len(img_bytes)

                    try:
                        fmt, canonical_mime, width, height = validate_and_inspect_image_bytes(
                            img_bytes,
                            max_upload_mb=settings.MAX_UPLOAD_SIZE_MB,
                            allowed_formats=ALLOWED_ZIP_IMAGE_FORMATS,
                            min_dimension=16,
                            max_dimension=10000,
                            max_pixels=40_000_000,
                        )
                    except (OverflowError, ValueError) as exc:
                        invalid_archive_images.append({"filename": img_filename, "error": str(exc)})
                        evidence_entries[img_filename] = {
                            "filename": img_filename,
                            "valid": False,
                            "error": str(exc),
                            "sha256": hashlib.sha256(img_bytes).hexdigest() if img_bytes else None,
                            "size_bytes": len(img_bytes),
                            "staged_path": None,
                            "image_key": None,
                        }
                        continue

                    sha_hex = hashlib.sha256(img_bytes).hexdigest()
                    evidence_sha256_seen.setdefault(sha_hex, []).append(img_filename)

                    img_key = f"IMG-{uuid4().hex[:10].upper()}"
                    ext = EXT_FOR_ZIP_FORMAT.get(fmt, ".png")
                    staged_path = stage_dir / f"{img_key}{ext}"
                    staged_path.write_bytes(img_bytes)

                    evidence_entries[img_filename] = {
                        "filename": img_filename,
                        "valid": True,
                        "error": None,
                        "format": fmt,
                        "content_type": canonical_mime,
                        "width": width,
                        "height": height,
                        "size_bytes": len(img_bytes),
                        "sha256": sha_hex,
                        "image_key": img_key,
                        "staged_path": str(staged_path),
                    }
                    continue

                if posix.parts[0].lower() == "evidence" and len(posix.parts) > 2:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Nested subdirectories inside evidence/ are not allowed ('{norm_path}'). Place images directly under evidence/.",
                    )

        if len(workbook_candidates) == 0 or workbook_bytes is None or workbook_name is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="ZIP package must contain a valid .xlsx workbook (e.g. return_claims.xlsx) at archive root.",
            )
        if len(workbook_candidates) > 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"ZIP package must contain exactly one .xlsx workbook; found {len(workbook_candidates)} ({', '.join(workbook_candidates)}).",
            )
    except Exception:
        cleanup_preview_staging(preview_id)
        raise

    return {
        "workbook_name": workbook_name,
        "workbook_bytes": workbook_bytes,
        "evidence_entries": evidence_entries,
        "duplicate_archive_filenames": sorted(duplicate_archive_filenames),
        "duplicate_sha256_groups": {k: v for k, v in evidence_sha256_seen.items() if len(v) > 1},
        "invalid_archive_images": invalid_archive_images,
        "total_evidence_images": len(evidence_entries),
    }


def _create_sample_product_image(label: str, subtitle: str, bg_rgb: tuple[int, int, int], fmt: str) -> bytes:
    img = Image.new("RGB", (480, 320), color=bg_rgb)
    draw = ImageDraw.Draw(img)
    draw.rectangle([(24, 24), (456, 296)], outline=(32, 40, 51), width=4)
    draw.text((48, 84), "RETURN SHIELD AI - CUSTOMER EVIDENCE SAMPLE", fill=(32, 40, 51))
    draw.text((48, 130), label, fill=(20, 24, 31))
    draw.text((48, 175), subtitle, fill=(65, 78, 95))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def build_sample_zip_template(xlsx_bytes: bytes) -> bytes:
    """Create a ready-to-use return_claims_import.zip containing return_claims.xlsx + evidence/ sample photos."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("return_claims.xlsx", xlsx_bytes)
        zf.writestr(
            "evidence/CLM-EVIDENCE-001.jpg",
            _create_sample_product_image("Order Sample: Headphones", "Left earcup damage - sample photo 1", (236, 242, 248), "JPEG"),
        )
        zf.writestr(
            "evidence/CLM-EVIDENCE-002.jpg",
            _create_sample_product_image("Order Sample: Smartwatch Box", "Outer tamper seal intact - photo 2", (245, 240, 232), "JPEG"),
        )
        zf.writestr(
            "evidence/CLM-EVIDENCE-003.png",
            _create_sample_product_image("Order Sample: Empty Tray", "Missing wearable unit inside tray - photo 3", (238, 246, 240), "PNG"),
        )
    return buf.getvalue()
