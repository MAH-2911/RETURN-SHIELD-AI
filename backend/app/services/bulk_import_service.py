from datetime import date, datetime, timedelta, timezone
import hashlib
import io
from pathlib import Path
import random
import re
import time
from typing import Any
from uuid import uuid4
import zipfile
from fastapi import HTTPException, status
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from pymongo import DESCENDING
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.routes.events import publish_workflow_event
from app.audit.logger import record_audit_event
from app.core.claim_identity import compute_canonical_claim_fingerprint, compute_content_fingerprint
from app.core.config import get_settings
from app.core.workflow import find_eligible_delivery_agents
from app.cv.evidence import ensure_catalog_reference_image
from app.database.mongodb import mongo_manager, serialize_doc
from app.services.bulk_zip_package import (
    MAX_IMAGES_PER_CLAIM,
    build_sample_zip_template,
    cleanup_preview_staging,
    extract_and_validate_zip_package,
    get_preview_staging_root,
)
from app.services.claim_creation_service import create_and_assign_claim_record
from app.services.email_service import dispatch_assignment_notification
from app.services.evidence_service import persist_verified_evidence_file, remove_evidence_records_and_files

MAX_IMPORT_FILE_BYTES = 10 * 1024 * 1024
MAX_IMPORT_ROWS = 500
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CUSTOMER_ID_PATTERN = re.compile(r"^CUST-\d{3,8}$", re.IGNORECASE)
ORDER_ID_PATTERN = re.compile(r"^ORD-\d{3,8}$", re.IGNORECASE)

ALLOWED_RETURN_REASON_CATEGORIES: dict[str, str] = {
    "empty box": "Empty Box",
    "empty box received": "Empty Box Received",
    "damaged in transit": "Damaged in Transit",
    "defective product": "Defective Product",
    "defective / not working": "Defective / Not Working",
    "defective/not working": "Defective / Not Working",
    "wrong item received": "Wrong Item Received",
    "wrong item / counterfeit": "Wrong Item / Counterfeit",
    "wrong item/counterfeit": "Wrong Item / Counterfeit",
    "wrong item": "Wrong Item Received",
    "missing parts": "Missing Parts",
    "missing accessories": "Missing Accessories",
    "used / altered item": "Used / Altered Item",
    "used/altered item": "Used / Altered Item",
    "policy exception": "Policy Exception",
    "size / fit issue": "Size / Fit Issue",
    "size/fit issue": "Size / Fit Issue",
}

ALLOWED_PAYMENT_METHODS = {
    "upi": "UPI",
    "card": "Card (Tokenized)",
    "card (tokenized)": "Card (Tokenized)",
    "credit card": "Card (Tokenized)",
    "debit card": "Card (Tokenized)",
    "netbanking": "NetBanking",
    "net banking": "NetBanking",
    "cod": "COD",
    "cash on delivery": "COD",
}

FORBIDDEN_SPREADSHEET_FIELDS = {
    "assigned_delivery_agent_id",
    "delivery_agent_id",
    "role",
    "user_role",
    "access_status",
    "is_active",
    "risk_score",
    "risk_category",
    "supervisor_review_status",
}

HEADER_ALIASES: dict[str, str] = {
    "customer_id": "customer_id",
    "customer_name": "customer_name",
    "customer_email": "customer_email",
    "customer_phone": "customer_phone",
    "phone_masked": "customer_phone",
    "shipping_city": "shipping_city",
    "city": "shipping_city",
    "shipping_pin": "shipping_pin",
    "pin_code": "shipping_pin",
    "postal_code": "shipping_pin",
    "address_line": "address_line",
    "shipping_information": "address_line",
    "shipping_address": "address_line",
    "order_id": "order_id",
    "product_sku": "product_sku",
    "product_id": "product_sku",
    "sku": "product_sku",
    "product_name": "product_name",
    "product_category": "product_category",
    "category": "product_category",
    "product_price": "product_price_inr",
    "product_price_inr": "product_price_inr",
    "order_date": "order_date",
    "delivery_date": "delivery_date",
    "return_request_date": "return_request_date",
    "return_reason": "return_reason_category",
    "return_reason_category": "return_reason_category",
    "additional_claim_description": "return_reason_text",
    "return_reason_text": "return_reason_text",
    "claim_description": "return_reason_text",
    "refund_amount": "refund_amount_inr",
    "refund_amount_inr": "refund_amount_inr",
    "payment_method": "payment_method",
    "outbound_weight_grams": "outbound_weight_grams",
    "courier_inbound_weight_grams": "courier_inbound_weight_grams",
    "inbound_weight_grams": "courier_inbound_weight_grams",
    "product_condition": "product_condition",
    "tracking_information": "tracking_information",
    "tracking_id": "tracking_information",
    "return_status": "return_status",
    "status": "return_status",
    "return_request_id": "external_request_id",
    "external_request_id": "external_request_id",
    "return_id": "external_request_id",
    "evidence_image_filenames": "evidence_image_filenames",
    "evidence_image_filename": "evidence_image_filenames",
    "evidence_images": "evidence_image_filenames",
    "evidence_image": "evidence_image_filenames",
    "evidence_filenames": "evidence_image_filenames",
    "evidence_filename": "evidence_image_filenames",
    "evidence_file_names": "evidence_image_filenames",
    "image_filenames": "evidence_image_filenames",
    "image_filename": "evidence_image_filenames",
    "evidence_files": "evidence_image_filenames",
    "evidence_file": "evidence_image_filenames",
    "evidence_photos": "evidence_image_filenames",
    "evidence_photo": "evidence_image_filenames",
    "photo_filenames": "evidence_image_filenames",
    "photo_filename": "evidence_image_filenames",
    "evidence_description": "evidence_description",
    "evidence_notes": "evidence_description",
    "evidence_note": "evidence_description",
    "evidence_caption": "evidence_description",
    "image_description": "evidence_description",
    "customer_evidence_description": "evidence_description",
}

TEMPLATE_COLUMNS: list[tuple[str, str, str, str]] = [
    ("customer_id", "Optional (e.g. CUST-1048)", "Optional existing Customer ID (leave blank to auto-create from email/name)", "CUST-1048"),
    ("customer_name*", "Required for new customers", "Customer full name (2-120 chars)", "Rohan Deshmukh"),
    ("customer_email*", "Required for new customers", "Valid customer email address", "rohan.deshmukh@example.in"),
    ("customer_phone", "Optional", "Masked phone number", "+91-98XXXX1001"),
    ("shipping_city*", "Required for new customer/order", "Delivery/return pickup city", "Pune"),
    ("shipping_pin*", "Required for new customer/order", "Postal PIN code (5-12 chars)", "411038"),
    ("address_line", "Optional", "Shipping/pickup street address", "14 FC Road, Shivajinagar"),
    ("order_id", "Optional (e.g. ORD-9501)", "Existing or new unique Order ID (leave blank to auto-generate)", "ORD-9610"),
    ("product_sku*", "Required", "Product SKU code (existing like WH-400BLK or new SKU)", "WH-400BLK"),
    ("product_name*", "Required for new SKU", "Product display name", "Studio Wireless Headphones"),
    ("product_category", "Optional", "Product category (defaults to General Merchandise)", "Electronics"),
    ("product_price_inr*", "Required (> 0)", "Unit product price in INR", "4999"),
    ("order_date", "Optional (YYYY-MM-DD)", "Order placement date", "2026-12-01"),
    ("delivery_date", "Optional (YYYY-MM-DD)", "Parcel delivery date (>= order_date)", "2026-12-05"),
    ("return_request_date", "Optional (YYYY-MM-DD)", "Customer return request date (>= delivery_date)", "2026-12-08"),
    ("return_reason_category*", "Required", "Accepted categories: Empty Box, Empty Box Received, Damaged in Transit, Defective Product, Defective / Not Working, Wrong Item Received, Wrong Item / Counterfeit, Missing Parts, Missing Accessories, Used / Altered Item, Policy Exception, Size / Fit Issue", "Damaged in Transit"),
    ("return_reason_text*", "Required (>= 5 chars)", "Detailed customer claim description", "Outer parcel corner crushed and left earcup unresponsive upon opening."),
    ("refund_amount_inr*", "Required (> 0)", "Requested refund amount in INR", "4999"),
    ("payment_method", "Optional", "Allowed: UPI, Card (Tokenized), NetBanking, COD (default UPI)", "UPI"),
    ("outbound_weight_grams", "Optional (> 0)", "Outbound shipment weight in grams (default 520)", "520"),
    ("courier_inbound_weight_grams", "Optional (>= 0)", "Measured inbound return weight in grams if recorded", "495"),
    ("product_condition", "Optional", "Reported product condition note", "Packaging Damaged"),
    ("tracking_information", "Optional", "Logistics tracking number reference", "TRK-IN-884120"),
    ("return_status", "Optional (blank or NEW)", "Initial state only (blank or NEW; workflow/risk statuses cannot be forced via Excel)", "NEW"),
    ("evidence_image_filenames", "Optional (ZIP uploads: semicolon-separated)", "Exact filenames inside ZIP evidence/ folder (e.g. CLM-EVIDENCE-002.jpg;CLM-EVIDENCE-003.png)", "CLM-EVIDENCE-002.jpg;CLM-EVIDENCE-003.png"),
    ("evidence_description", "Optional", "Customer description of submitted return evidence photo(s)", "Customer photo showing crushed corner flap"),
]

REQUIRED_TEMPLATE_HEADERS = {
    "product_sku",
    "return_reason_category",
    "return_reason_text",
    "refund_amount_inr",
}


def _normalize_header(raw: Any) -> str:
    txt = str(raw or "").strip().lower().rstrip("*").strip()
    txt = re.sub(r"\(.*?\)", "", txt).strip()
    txt = re.sub(r"[^a-z0-9]+", "_", txt).strip("_")
    return HEADER_ALIASES.get(txt, txt)


def _safe_excel_text(value: Any) -> str:
    txt = str(value or "")
    if txt and txt[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + txt
    return txt


def _has_formula_injection(raw_value: Any, *, allow_phone_plus: bool = False) -> bool:
    if not isinstance(raw_value, str):
        return False
    stripped = raw_value.lstrip()
    if not stripped:
        return False
    first = stripped[0]
    if first in ("=", "@", "\t", "\r"):
        return True
    if first == "+":
        if allow_phone_plus and re.match(r"^\+[\d\s\-X]{6,22}$", stripped, re.IGNORECASE):
            return False
        # Pure positive numeric literal like "+100" vs "+cmd|..."
        if re.match(r"^\+\d+(\.\d+)?$", stripped):
            return False
        return True
    if first == "-":
        # Reject text formulas like -1+cmd or -cmd
        if re.match(r"^-\d+(\.\d+)?$", stripped):
            return False
        return True
    return False


def _parse_excel_date(raw: Any, field_name: str) -> datetime | None:
    if raw is None or str(raw).strip() == "":
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, date):
        return datetime(raw.year, raw.month, raw.day, tzinfo=timezone.utc)
    txt = str(raw).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(txt, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        raise ValueError(f"Invalid date format for '{field_name}' (use YYYY-MM-DD).")


def _parse_float(raw: Any, field_name: str, *, allow_zero: bool = False) -> float | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        val = float(str(raw).replace(",", "").strip())
    except ValueError:
        raise ValueError(f"Invalid numeric value for '{field_name}'.")
    if allow_zero:
        if val < 0:
            raise ValueError(f"'{field_name}' cannot be negative.")
    else:
        if val <= 0:
            raise ValueError(f"'{field_name}' must be greater than 0.")
    return round(val, 2)


def generate_bulk_import_template(*, include_zip_samples: bool = False) -> bytes:
    """Generate formatted downloadable Excel (.xlsx) template matching the Return Shield AI schema."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Return_Claims_Import"

    header_fill = PatternFill(start_color="202833", end_color="202833", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=10)

    headers = [col[0] for col in TEMPLATE_COLUMNS]
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = 24

    sample_row_1 = [
        "",
        "Aarav Kulkarni",
        "aarav.kulkarni@example.in",
        "+91-98XXXX2101",
        "Pune",
        "411038",
        "14 FC Road, Shivajinagar",
        "",
        "WH-400BLK",
        "Studio Wireless Headphones",
        "Electronics",
        4999,
        "2026-12-01",
        "2026-12-05",
        "2026-12-08",
        "Damaged in Transit",
        "Outer shipping box crushed cleanly and right speaker cushion detached.",
        4999,
        "UPI",
        520,
        495,
        "Opened Box",
        "TRK-IN-991001",
        "NEW",
        "CLM-EVIDENCE-001.jpg" if include_zip_samples else "",
        "Customer photo showing damaged headphone earcup" if include_zip_samples else "",
    ]
    sample_row_2 = [
        "",
        "Meera Iyer",
        "meera.iyer@example.in",
        "+91-97XXXX4402",
        "Bengaluru",
        "560034",
        "88 Indiranagar 100ft Rd",
        "",
        "SMW-900PRO",
        "Pro AMOLED Smartwatch",
        "Wearables",
        12999,
        "2026-12-02",
        "2026-12-06",
        "2026-12-09",
        "Empty Box",
        "Customer reported sealed carton arrived empty without watch unit inside.",
        12999,
        "Card (Tokenized)",
        310,
        140,
        "Missing Item",
        "TRK-IN-991002",
        "NEW",
        "CLM-EVIDENCE-002.jpg;CLM-EVIDENCE-003.png" if include_zip_samples else "",
        "Customer photos showing sealed outer carton and empty tray" if include_zip_samples else "",
    ]
    ws.append(sample_row_1)
    ws.append(sample_row_2)

    ref_ws = wb.create_sheet("Field_Reference")
    ref_ws.append(["Column Header", "Requirement", "Validation Rule / Notes", "Example Value"])
    for col_idx in range(1, 5):
        c = ref_ws.cell(row=1, column=col_idx)
        c.fill = header_fill
        c.font = header_font
        ref_ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = 36
    for col_name, req_flag, desc, example in TEMPLATE_COLUMNS:
        ref_ws.append([col_name, req_flag, desc, example])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_bulk_zip_template() -> bytes:
    """Generate downloadable ZIP package containing return_claims.xlsx and sample evidence/ photos."""
    xlsx_bytes = generate_bulk_import_template(include_zip_samples=True)
    return build_sample_zip_template(xlsx_bytes)


def _validate_xlsx_container(filename: str, raw: bytes) -> None:
    ext = Path(filename or "").suffix.lower()
    if ext != ".xlsx":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported spreadsheet format. Only validated .xlsx Excel workbooks are supported.",
        )
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded Excel file is empty.")
    if len(raw) > MAX_IMPORT_FILE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Excel file exceeds the 10 MB maximum upload limit.",
        )
    if raw[:4] != b"PK\x03\x04":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Excel file signature: file content does not match the .xlsx container format.",
        )
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = set(zf.namelist())
            if "[Content_Types].xml" not in names or not any(n.startswith("xl/workbook") for n in names):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Corrupted or incomplete .xlsx workbook structure.",
                )
            if any("vbaproject" in n.lower() for n in names):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Macro-enabled workbooks are blocked for security reasons.",
                )
    except zipfile.BadZipFile:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid .xlsx archive: unable to verify workbook integrity.",
        )


def preview_bulk_excel_import(
    db: Database,
    *,
    filename: str,
    raw: bytes,
    actor: dict[str, Any],
) -> dict[str, Any]:
    preview_id = f"PRV-{uuid4().hex[:10].upper()}"
    ext = Path(filename or "").suffix.lower()
    is_zip_package = ext == ".zip"

    evidence_entries: dict[str, dict[str, Any]] = {}
    duplicate_archive_filenames: set[str] = set()
    duplicate_sha256_groups: dict[str, list[str]] = {}
    invalid_archive_images: list[dict[str, str]] = []
    workbook_name = Path(filename or "upload.xlsx").name
    workbook_bytes = raw

    if is_zip_package:
        zip_res = extract_and_validate_zip_package(raw, preview_id=preview_id)
        workbook_name = zip_res["workbook_name"]
        workbook_bytes = zip_res["workbook_bytes"]
        evidence_entries = zip_res["evidence_entries"]
        duplicate_archive_filenames = set(zip_res["duplicate_archive_filenames"])
        duplicate_sha256_groups = zip_res["duplicate_sha256_groups"]
        invalid_archive_images = zip_res["invalid_archive_images"]

    try:
        _validate_xlsx_container(workbook_name, workbook_bytes)

        try:
            wb = openpyxl.load_workbook(io.BytesIO(workbook_bytes), read_only=True, data_only=True)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unable to parse Excel workbook: {exc}",
            )

        try:
            ws = wb["Return_Claims_Import"] if "Return_Claims_Import" in wb.sheetnames else wb.active
            rows_iter = ws.iter_rows(values_only=True)
            try:
                header_row = next(rows_iter)
            except StopIteration:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Excel sheet contains no header row.")

            normalized_headers = [_normalize_header(h) for h in header_row]
            forbidden_present = [h for h in normalized_headers if h in FORBIDDEN_SPREADSHEET_FIELDS]
            if forbidden_present:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Forbidden workflow/RBAC override columns detected in Excel: {', '.join(forbidden_present)}.",
                )

            missing_headers = sorted(REQUIRED_TEMPLATE_HEADERS - set(normalized_headers))
            if missing_headers:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Missing required Excel column(s): {', '.join(missing_headers)}.",
                )

            raw_data_rows: list[tuple[int, dict[str, Any]]] = []
            for excel_row_idx, values in enumerate(rows_iter, start=2):
                if all(v is None or str(v).strip() == "" for v in values):
                    continue
                row_map: dict[str, Any] = {}
                for idx, col_key in enumerate(normalized_headers):
                    if col_key and idx < len(values):
                        row_map[col_key] = values[idx]
                raw_data_rows.append((excel_row_idx, row_map))
                if len(raw_data_rows) > MAX_IMPORT_ROWS:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Bulk import exceeds the {MAX_IMPORT_ROWS}-row limit per Excel upload.",
                    )
        finally:
            wb.close()

        if not raw_data_rows:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded Excel workbook contains no claim data rows.")
    except Exception:
        if is_zip_package:
            cleanup_preview_staging(preview_id)
        raise

    # Batch-load existing DB lookup sets once (no N+1 query per Excel row)
    existing_customers_by_id = {
        c["customer_id"]: c
        for c in db["customers"].find({}, {"customer_id": 1, "email": 1, "full_name": 1, "city": 1, "pin_code": 1})
    }
    existing_customers_by_email = {
        str(c.get("email") or "").lower(): c["customer_id"]
        for c in existing_customers_by_id.values()
        if c.get("email")
    }
    existing_orders = {
        o["order_id"]: o
        for o in db["orders"].find({}, {"order_id": 1, "customer_id": 1, "sku": 1, "order_value_inr": 1, "payment_method": 1})
    }
    existing_products = {
        p["sku"]: p
        for p in db["products"].find({}, {"sku": 1, "name": 1, "category": 1, "price_inr": 1, "weight_grams": 1})
    }
    existing_fp_to_claim: dict[str, str] = {}
    existing_auto_cfp_to_claim: dict[str, str] = {}
    for c in db["return_claims"].find(
        {},
        {
            "claim_id": 1,
            "claim_fingerprint": 1,
            "content_fingerprint": 1,
            "order_id_auto_generated": 1,
            "customer_id": 1,
            "order_id": 1,
            "product_sku": 1,
            "return_reason_category": 1,
            "return_reason_text": 1,
            "refund_amount_inr": 1,
            "return_request_date": 1,
            "external_request_id": 1,
        },
    ):
        cid_str = str(c.get("claim_id") or "")
        fp_val = c.get("claim_fingerprint") or compute_canonical_claim_fingerprint(
            customer_id=str(c.get("customer_id") or ""),
            order_id=str(c.get("order_id") or ""),
            product_sku=str(c.get("product_sku") or ""),
            return_reason_category=str(c.get("return_reason_category") or ""),
            return_reason_text=str(c.get("return_reason_text") or ""),
            refund_amount_inr=float(c.get("refund_amount_inr") or 0.0),
            return_request_date=c.get("return_request_date"),
            external_request_id=c.get("external_request_id"),
        )
        if fp_val and fp_val not in existing_fp_to_claim:
            existing_fp_to_claim[fp_val] = cid_str
        if c.get("order_id_auto_generated"):
            cfp_val = c.get("content_fingerprint") or compute_content_fingerprint(
                customer_id=str(c.get("customer_id") or ""),
                product_sku=str(c.get("product_sku") or ""),
                return_reason_category=str(c.get("return_reason_category") or ""),
                return_reason_text=str(c.get("return_reason_text") or ""),
                refund_amount_inr=float(c.get("refund_amount_inr") or 0.0),
                return_request_date=c.get("return_request_date"),
                external_request_id=c.get("external_request_id"),
            )
            if cfp_val and cfp_val not in existing_auto_cfp_to_claim:
                existing_auto_cfp_to_claim[cfp_val] = cid_str

    seen_fingerprints: dict[str, int] = {}
    seen_auto_cfps: dict[str, int] = {}
    referenced_filenames: set[str] = set()
    matched_images_count = 0
    missing_image_ref_count = 0
    row_results: list[dict[str, Any]] = []
    valid_records: list[dict[str, Any]] = []

    valid_count = 0
    invalid_count = 0
    duplicate_count = 0

    for row_num, r in raw_data_rows:
        errors: list[str] = []
        missing_fields: list[str] = []
        is_duplicate = False

        # Formula injection screening across all fields
        for k, val in r.items():
            if _has_formula_injection(val, allow_phone_plus=(k == "customer_phone")):
                errors.append(f"Unsafe spreadsheet formula/prefix rejected in column '{k}'.")

        cust_id_raw = str(r.get("customer_id") or "").strip().upper()
        cust_name = str(r.get("customer_name") or "").strip()
        cust_email = str(r.get("customer_email") or "").strip().lower()
        cust_phone = str(r.get("customer_phone") or "+91-98XXXX1000").strip()[:24]
        city = str(r.get("shipping_city") or "").strip()
        pin = str(r.get("shipping_pin") or "").strip()
        address = str(r.get("address_line") or "").strip()

        order_id_raw = str(r.get("order_id") or "").strip().upper()
        sku = str(r.get("product_sku") or "").strip().upper()
        prod_name = str(r.get("product_name") or "").strip()
        prod_cat = str(r.get("product_category") or "General Merchandise").strip() or "General Merchandise"
        reason_cat = str(r.get("return_reason_category") or "").strip()
        reason_text = str(r.get("return_reason_text") or "").strip()
        condition_note = str(r.get("product_condition") or "").strip()
        tracking_info = str(r.get("tracking_information") or "").strip()
        status_raw = str(r.get("return_status") or "").strip().upper()
        payment_raw = str(r.get("payment_method") or "UPI").strip()
        external_req_id = str(r.get("external_request_id") or "").strip()
        existing_dup_claim_id: str | None = None

        # Customer validation (existing customer_id OR email match OR new customer fields)
        linked_cust = existing_customers_by_id.get(cust_id_raw) if cust_id_raw else None
        if cust_id_raw and not CUSTOMER_ID_PATTERN.match(cust_id_raw):
            errors.append("Invalid customer_id format (expected CUST-XXXX).")
        if linked_cust is None:
            if not cust_name:
                missing_fields.append("customer_name")
            if not cust_email:
                missing_fields.append("customer_email")
            elif not EMAIL_PATTERN.match(cust_email):
                errors.append(f"Invalid customer_email '{cust_email}'.")
            if not city:
                missing_fields.append("shipping_city")
            if not pin:
                missing_fields.append("shipping_pin")
            elif len(pin) < 5 or len(pin) > 12:
                errors.append("shipping_pin must be 5-12 characters.")
        else:
            if cust_email and not EMAIL_PATTERN.match(cust_email):
                errors.append(f"Invalid customer_email '{cust_email}'.")
            cust_name = cust_name or str(linked_cust.get("full_name") or "")
            cust_email = cust_email or str(linked_cust.get("email") or "").lower()
            city = city or str(linked_cust.get("city") or "Pune")
            pin = pin or str(linked_cust.get("pin_code") or "411038")

        # Product SKU & price validation
        if not sku:
            missing_fields.append("product_sku")
        linked_prod = existing_products.get(sku) if sku else None
        prod_price: float | None = None
        try:
            prod_price = _parse_float(r.get("product_price_inr"), "product_price_inr")
        except ValueError as exc:
            errors.append(str(exc))

        if linked_prod is None and sku:
            if not prod_name:
                missing_fields.append("product_name")
            if prod_price is None and "product_price_inr" not in " ".join(errors):
                missing_fields.append("product_price_inr")
        elif linked_prod is not None:
            prod_name = prod_name or str(linked_prod.get("name") or sku)
            if prod_price is None:
                prod_price = float(linked_prod.get("price_inr") or 0)

        # Refund amount & weights
        refund_amt: float | None = None
        try:
            refund_amt = _parse_float(r.get("refund_amount_inr"), "refund_amount_inr")
            if refund_amt is None:
                missing_fields.append("refund_amount_inr")
        except ValueError as exc:
            errors.append(str(exc))

        outbound_w: float | None = None
        inbound_w: float | None = None
        try:
            outbound_w = _parse_float(r.get("outbound_weight_grams"), "outbound_weight_grams")
        except ValueError as exc:
            errors.append(str(exc))
        try:
            inbound_w = _parse_float(r.get("courier_inbound_weight_grams"), "courier_inbound_weight_grams", allow_zero=True)
        except ValueError as exc:
            errors.append(str(exc))

        # Dates
        order_dt = delivery_dt = return_dt = None
        try:
            order_dt = _parse_excel_date(r.get("order_date"), "order_date")
            delivery_dt = _parse_excel_date(r.get("delivery_date"), "delivery_date")
            return_dt = _parse_excel_date(r.get("return_request_date"), "return_request_date")
            if order_dt and delivery_dt and delivery_dt < order_dt:
                errors.append("delivery_date cannot precede order_date.")
            if delivery_dt and return_dt and return_dt < delivery_dt:
                errors.append("return_request_date cannot precede delivery_date.")
        except ValueError as exc:
            errors.append(str(exc))

        # Reasons & Status & Payment Method
        canonical_reason_cat = ""
        if not reason_cat or len(reason_cat) < 2:
            missing_fields.append("return_reason_category")
        else:
            norm_cat_key = re.sub(r"\s+", " ", reason_cat).strip().lower()
            canonical_reason_cat = ALLOWED_RETURN_REASON_CATEGORIES.get(norm_cat_key, "")
            if not canonical_reason_cat:
                errors.append(
                    f"Unsupported return_reason_category '{reason_cat}'. Allowed: Damaged in Transit, Empty Box, Empty Box Received, Defective Product, Defective / Not Working, Wrong Item Received, Wrong Item / Counterfeit, Missing Parts, Missing Accessories, Used / Altered Item, Policy Exception, Size / Fit Issue."
                )
        if not reason_text:
            missing_fields.append("return_reason_text")
        elif len(reason_text) < 5:
            errors.append("return_reason_text must be at least 5 characters.")

        if status_raw and status_raw != "NEW":
            errors.append(f"Invalid initial return_status '{status_raw}' (must be blank or NEW).")

        canonical_payment = ALLOWED_PAYMENT_METHODS.get(payment_raw.lower())
        if not canonical_payment:
            errors.append(f"Unsupported payment_method '{payment_raw}'.")

        resolved_reason_cat = canonical_reason_cat or reason_cat[:80]

        enriched_text = reason_text
        notes_suffix = []
        if condition_note:
            notes_suffix.append(f"Condition: {condition_note}")
        if tracking_info:
            notes_suffix.append(f"Tracking: {tracking_info}")
        if notes_suffix:
            enriched_text = f"{reason_text} ({'; '.join(notes_suffix)})"[:1000]

        # Order ID validation & canonical fingerprint duplicate checks
        if order_id_raw and not ORDER_ID_PATTERN.match(order_id_raw):
            errors.append("Invalid order_id format (expected ORD-XXXX).")

        resolved_cust_key = (
            cust_id_raw
            or existing_customers_by_email.get(cust_email)
            or (f"EMAIL:{cust_email}" if cust_email else "")
        )
        canonical_fp: str | None = None
        content_fp: str | None = None
        if not missing_fields and resolved_cust_key and sku and refund_amt is not None and reason_cat and reason_text:
            canonical_fp = compute_canonical_claim_fingerprint(
                customer_id=resolved_cust_key,
                order_id=order_id_raw,
                product_sku=sku,
                return_reason_category=resolved_reason_cat,
                return_reason_text=enriched_text,
                refund_amount_inr=float(refund_amt or 0.0),
                return_request_date=return_dt.isoformat() if return_dt else None,
                external_request_id=external_req_id or None,
            )
            content_fp = compute_content_fingerprint(
                customer_id=resolved_cust_key,
                product_sku=sku,
                return_reason_category=resolved_reason_cat,
                return_reason_text=enriched_text,
                refund_amount_inr=float(refund_amt or 0.0),
                return_request_date=return_dt.isoformat() if return_dt else None,
                external_request_id=external_req_id or None,
            )

            if order_id_raw:
                if canonical_fp in existing_fp_to_claim:
                    is_duplicate = True
                    existing_dup_claim_id = existing_fp_to_claim[canonical_fp]
                    errors.append(
                        f"Duplicate claim detected: matching claim '{existing_dup_claim_id}' already exists in MongoDB."
                    )
                elif canonical_fp in seen_fingerprints:
                    is_duplicate = True
                    errors.append(
                        f"Duplicate claim row detected within uploaded spreadsheet (matches row {seen_fingerprints[canonical_fp]})."
                    )
            else:
                if content_fp in existing_auto_cfp_to_claim:
                    is_duplicate = True
                    existing_dup_claim_id = existing_auto_cfp_to_claim[content_fp]
                    errors.append(
                        f"Duplicate claim detected: matching claim '{existing_dup_claim_id}' already exists in MongoDB."
                    )
                elif content_fp in seen_auto_cfps:
                    is_duplicate = True
                    errors.append(
                        f"Duplicate claim row detected within uploaded spreadsheet (matches row {seen_auto_cfps[content_fp]})."
                    )

        if missing_fields:
            errors.insert(0, f"Missing mandatory field(s): {', '.join(missing_fields)}.")

        # Validate Evidence Image Filenames (semicolon-separated) & exact ZIP evidence/ match
        raw_ev_refs = str(r.get("evidence_image_filenames") or "").strip()
        ev_desc = str(r.get("evidence_description") or "").strip()[:500]
        ev_refs = [seg.strip() for seg in raw_ev_refs.split(";") if seg.strip()] if raw_ev_refs else []
        row_evidence_items: list[dict[str, Any]] = []
        row_staged_evidence: list[dict[str, Any]] = []
        ev_has_issue = False

        if len(ev_refs) > MAX_IMAGES_PER_CLAIM:
            ev_has_issue = True
            errors.append(f"Row references {len(ev_refs)} images (maximum {MAX_IMAGES_PER_CLAIM} per claim).")

        if ev_refs and not is_zip_package:
            ev_has_issue = True
            errors.append("Evidence image filenames require uploading a .zip package containing an evidence/ folder.")
            for ref in ev_refs:
                missing_image_ref_count += 1
                row_evidence_items.append({"filename": ref, "valid": False, "error": "ZIP package required"})
        elif ev_refs:
            seen_in_row: set[str] = set()
            for ref in ev_refs:
                if "/" in ref or "\\" in ref or ".." in ref:
                    ev_has_issue = True
                    errors.append(f"Invalid evidence filename '{ref}': provide bare filename only without paths.")
                    row_evidence_items.append({"filename": ref, "valid": False, "error": "Path characters forbidden"})
                    continue
                if ref in seen_in_row:
                    ev_has_issue = True
                    errors.append(f"Duplicate evidence filename '{ref}' listed twice on the same claim row.")
                    row_evidence_items.append({"filename": ref, "valid": False, "error": "Duplicate filename on row"})
                    continue
                seen_in_row.add(ref)

                if ref in duplicate_archive_filenames:
                    ev_has_issue = True
                    errors.append(f"Ambiguous duplicate filename '{ref}' inside ZIP evidence/ folder.")
                    row_evidence_items.append({"filename": ref, "valid": False, "error": "Duplicate file in ZIP"})
                    continue

                entry = evidence_entries.get(ref)
                if entry is None:
                    ev_has_issue = True
                    missing_image_ref_count += 1
                    errors.append(f"Missing evidence image '{ref}': not found inside ZIP evidence/ folder.")
                    row_evidence_items.append({"filename": ref, "valid": False, "error": "Missing in evidence/ folder"})
                    continue

                referenced_filenames.add(ref)
                if not entry.get("valid"):
                    ev_has_issue = True
                    err_txt = str(entry.get("error") or "Invalid or corrupted image")
                    errors.append(f"Invalid evidence image '{ref}': {err_txt}")
                    row_evidence_items.append({"filename": ref, "valid": False, "error": err_txt})
                    continue

                matched_images_count += 1
                row_evidence_items.append({
                    "filename": ref,
                    "valid": True,
                    "image_key": entry["image_key"],
                    "format": entry["format"],
                    "width": entry["width"],
                    "height": entry["height"],
                    "sha256": entry["sha256"],
                    "error": None,
                })
                row_staged_evidence.append({
                    "filename": ref,
                    "image_key": entry["image_key"],
                    "staged_path": entry["staged_path"],
                    "evidence_description": ev_desc or None,
                })

        evidence_status = (
            "none"
            if not ev_refs
            else ("missing_or_invalid" if ev_has_issue else "matched")
        )

        if errors:
            if is_duplicate and not ev_has_issue:
                duplicate_count += 1
            else:
                invalid_count += 1
            row_status = "duplicate" if (is_duplicate and not ev_has_issue) else "invalid"
        else:
            valid_count += 1
            row_status = "valid"
            if order_id_raw and canonical_fp:
                seen_fingerprints[canonical_fp] = row_num
            elif content_fp:
                seen_auto_cfps[content_fp] = row_num

            valid_records.append({
                "row_number": row_num,
                "customer_id": cust_id_raw or existing_customers_by_email.get(cust_email) or "",
                "customer_name": cust_name,
                "customer_email": cust_email,
                "customer_phone": cust_phone or "+91-98XXXX1000",
                "shipping_city": city or "Pune",
                "shipping_pin": pin or "411038",
                "address_line": address or f"{city or 'Pune'} Main Road",
                "order_id": order_id_raw or "",
                "product_sku": sku,
                "product_name": prod_name or sku,
                "product_category": prod_cat,
                "product_price_inr": float(prod_price or refund_amt or 0.0),
                "order_date": order_dt.isoformat() if order_dt else None,
                "delivery_date": delivery_dt.isoformat() if delivery_dt else None,
                "return_request_date": return_dt.isoformat() if return_dt else None,
                "external_request_id": external_req_id or None,
                "return_reason_category": resolved_reason_cat,
                "return_reason_text": enriched_text,
                "refund_amount_inr": float(refund_amt or 0.0),
                "payment_method": canonical_payment or "UPI",
                "outbound_weight_grams": outbound_w,
                "courier_inbound_weight_grams": inbound_w,
                "evidence_description": ev_desc or None,
                "staged_evidence": row_staged_evidence,
            })

        row_results.append({
            "row_number": row_num,
            "status": row_status,
            "existing_claim_id": existing_dup_claim_id,
            "customer_name": cust_name or cust_id_raw or "Unknown",
            "customer_email": cust_email,
            "order_id": order_id_raw or "(Auto-Generate)",
            "product_sku": sku or "-",
            "product_name": prod_name or sku or "-",
            "return_reason_category": resolved_reason_cat or "-",
            "refund_amount_inr": refund_amt,
            "evidence_filenames": ev_refs,
            "evidence_description": ev_desc or None,
            "evidence_status": evidence_status,
            "evidence_items": row_evidence_items,
            "missing_fields": missing_fields,
            "errors": errors,
        })

    unreferenced_image_files = sorted(
        k for k in evidence_entries.keys() if k not in referenced_filenames
    )

    now = datetime.now(timezone.utc)
    file_hash = hashlib.sha256(raw).hexdigest()

    preview_doc = {
        "preview_id": preview_id,
        "filename": Path(filename).name,
        "is_zip_package": is_zip_package,
        "workbook_name": workbook_name,
        "file_hash": file_hash,
        "uploaded_by_user_code": actor["user_code"],
        "uploaded_by_email": actor["email"],
        "total_rows": len(raw_data_rows),
        "valid_rows": valid_count,
        "invalid_rows": invalid_count,
        "duplicate_rows": duplicate_count,
        "total_evidence_images": len(evidence_entries),
        "matched_evidence_images": matched_images_count,
        "missing_image_references": missing_image_ref_count,
        "unreferenced_image_files": unreferenced_image_files,
        "invalid_or_corrupted_images": len(invalid_archive_images),
        "invalid_image_details": invalid_archive_images,
        "duplicate_image_groups": list(duplicate_sha256_groups.values()),
        "row_results": row_results,
        "valid_records": valid_records,
        "created_at": now,
        "expires_at": now + timedelta(minutes=30),
    }
    db["claim_import_previews"].insert_one(preview_doc)

    has_err = (invalid_count + duplicate_count + len(invalid_archive_images) + len(unreferenced_image_files)) > 0
    return {
        "preview_id": preview_id,
        "filename": preview_doc["filename"],
        "is_zip_package": is_zip_package,
        "workbook_name": workbook_name,
        "total_rows": preview_doc["total_rows"],
        "valid_rows": valid_count,
        "invalid_rows": invalid_count,
        "duplicate_rows": duplicate_count,
        "total_evidence_images": preview_doc["total_evidence_images"],
        "matched_evidence_images": preview_doc["matched_evidence_images"],
        "missing_image_references": preview_doc["missing_image_references"],
        "unreferenced_image_files": unreferenced_image_files,
        "invalid_or_corrupted_images": preview_doc["invalid_or_corrupted_images"],
        "invalid_image_details": invalid_archive_images,
        "duplicate_image_groups": preview_doc["duplicate_image_groups"],
        "can_confirm": valid_count > 0,
        "error_report_available": has_err,
        "rows": row_results,
        "expires_at": preview_doc["expires_at"].isoformat(),
    }


def get_preview_staged_image_path(
    db: Database,
    *,
    preview_id: str,
    image_key: str,
    actor: dict[str, Any],
) -> tuple[Path, str]:
    preview = db["claim_import_previews"].find_one({"preview_id": preview_id})
    if not preview:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import preview not found or expired.")
    if preview["uploaded_by_user_code"] != actor["user_code"] and actor.get("role") not in ("admin", "System Administrator"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view this preview image.")

    safe_key = Path(image_key or "").name
    if not safe_key.startswith("IMG-"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid preview image key.")

    for row in preview.get("row_results") or []:
        for ev in row.get("evidence_items") or []:
            if ev.get("image_key") == safe_key and ev.get("valid"):
                fmt = str(ev.get("format") or "PNG").upper()
                ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(fmt, ".png")
                mime = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}.get(fmt, "image/png")
                fpath = get_preview_staging_root() / preview_id / f"{safe_key}{ext}"
                if fpath.is_file():
                    return fpath, mime
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preview evidence image not found.")


def generate_error_report_xlsx(db: Database, *, preview_id: str, actor: dict[str, Any]) -> bytes:
    preview = db["claim_import_previews"].find_one({"preview_id": preview_id})
    if not preview:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import preview not found or expired.")
    if preview["uploaded_by_user_code"] != actor["user_code"] and actor.get("role") not in ("admin", "System Administrator"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to download this import error report.")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Import_Validation_Errors"
    ws.append([
        "Row Number",
        "Validation Status",
        "Customer",
        "Customer Email",
        "Order ID",
        "Product SKU",
        "Evidence Image Filenames",
        "Missing Fields",
        "Error Details",
    ])

    failed_rows = [r for r in preview.get("row_results", []) if r.get("status") != "valid"]
    for row in failed_rows:
        ws.append([
            row.get("row_number"),
            _safe_excel_text(row.get("status")),
            _safe_excel_text(row.get("customer_name")),
            _safe_excel_text(row.get("customer_email")),
            _safe_excel_text(row.get("order_id")),
            _safe_excel_text(row.get("product_sku")),
            _safe_excel_text(";".join(row.get("evidence_filenames") or [])),
            _safe_excel_text(", ".join(row.get("missing_fields") or [])),
            _safe_excel_text(" | ".join(row.get("errors") or [])),
        ])

    if preview.get("is_zip_package"):
        ev_ws = wb.create_sheet("Archive_Evidence_Issues")
        ev_ws.append(["Issue Type", "Filename", "Details"])
        for inv in preview.get("invalid_image_details") or []:
            ev_ws.append(["invalid_or_corrupted_image", _safe_excel_text(inv.get("filename")), _safe_excel_text(inv.get("error"))])
        for unref in preview.get("unreferenced_image_files") or []:
            ev_ws.append(["unreferenced_image_in_zip", _safe_excel_text(unref), "Present in evidence/ folder but not referenced by any Excel row."])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _ensure_customer_for_row(db: Database, row: dict[str, Any], actor: dict[str, Any], now: datetime) -> str:
    if row["customer_id"] and db["customers"].find_one({"customer_id": row["customer_id"]}, {"_id": 1}):
        return row["customer_id"]

    if row["customer_email"]:
        by_email = db["customers"].find_one({"email": row["customer_email"]}, {"customer_id": 1})
        if by_email:
            return str(by_email["customer_id"])

    cid = row["customer_id"] or f"CUST-{random.randint(3000, 9999)}"
    while db["customers"].find_one({"customer_id": cid}, {"_id": 1}):
        cid = f"CUST-{random.randint(3000, 99999)}"

    db["customers"].insert_one({
        "customer_id": cid,
        "full_name": row["customer_name"],
        "email": row["customer_email"] or f"{cid.lower()}@example.in",
        "phone_masked": row["customer_phone"],
        "city": row["shipping_city"],
        "pin_code": row["shipping_pin"],
        "address_line": row["address_line"],
        "upi_verified": True,
        "device_ids": [],
        "ip_addresses": [],
        "created_at": now,
        "is_synthetic": True,
    })
    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="CUSTOMER_CREATED",
        record_ref=cid,
        details={"source": "excel_bulk_import", "city": row["shipping_city"]},
        is_synthetic=True,
    )
    return cid


def _ensure_product_for_row(db: Database, row: dict[str, Any]) -> dict[str, Any]:
    sku = row["product_sku"]
    existing = db["products"].find_one({"sku": sku})
    if existing:
        return existing
    weight = float(row["outbound_weight_grams"] or 480.0)
    price = float(row["product_price_inr"] or row["refund_amount_inr"] or 1000.0)
    doc = {
        "sku": sku,
        "name": row["product_name"] or sku,
        "category": row["product_category"] or "General Merchandise",
        "price_inr": price,
        "weight_grams": weight,
        "return_window_days": 10,
        "is_high_value": price >= 10000.0,
        "expected_ocr_tokens": [sku],
        "is_synthetic": True,
    }
    try:
        db["products"].insert_one(doc)
        settings = get_settings()
        ensure_catalog_reference_image(Path(settings.CATALOG_IMG_DIR), sku, doc["name"], [sku])
    except DuplicateKeyError:
        existing = db["products"].find_one({"sku": sku})
        if existing:
            return existing
    return doc


def _ensure_order_for_row(
    db: Database,
    row: dict[str, Any],
    customer_id: str,
    product_doc: dict[str, Any],
    actor: dict[str, Any],
    now: datetime,
) -> str:
    if row["order_id"] and db["orders"].find_one({"order_id": row["order_id"]}, {"_id": 1}):
        return row["order_id"]

    oid = row["order_id"] or f"ORD-{random.randint(9200, 9999)}"
    while db["orders"].find_one({"order_id": oid}, {"_id": 1}):
        oid = f"ORD-{random.randint(10000, 99999)}"

    deliv_dt = (
        datetime.fromisoformat(row["delivery_date"])
        if row.get("delivery_date")
        else (now - timedelta(days=2))
    )
    order_dt = (
        datetime.fromisoformat(row["order_date"])
        if row.get("order_date")
        else (deliv_dt - timedelta(days=3))
    )
    outbound_w = float(row["outbound_weight_grams"] or product_doc.get("weight_grams") or 520.0)
    db["orders"].insert_one({
        "order_id": oid,
        "customer_id": customer_id,
        "sku": product_doc["sku"],
        "quantity": 1,
        "order_value_inr": float(row["product_price_inr"] or product_doc.get("price_inr") or row["refund_amount_inr"]),
        "payment_method": row["payment_method"],
        "ordered_at": order_dt,
        "delivered_at": deliv_dt,
        "outbound_weight_grams": outbound_w,
        "shipping_city": row["shipping_city"],
        "shipping_pin": row["shipping_pin"],
        "device_id": None,
        "ip_address": None,
        "is_synthetic": True,
    })
    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="ORDER_CREATED",
        record_ref=oid,
        details={"source": "excel_bulk_import", "customer_id": customer_id, "sku": product_doc["sku"]},
        is_synthetic=True,
    )
    return oid


def dispatch_bulk_assignment_notifications_bg(
    import_id: str,
    claim_ids: list[str],
    actor_snap: dict[str, Any],
) -> None:
    """Throttled sequential background email dispatcher using idempotency keys to avoid SMTP bursts or duplicates."""
    db = mongo_manager.get_db()
    sent_count = 0
    failed_count = 0
    for cid in claim_ids:
        try:
            res = dispatch_assignment_notification(
                db,
                claim_id=cid,
                actor=actor_snap,
                trigger_mode="bulk_import_assignment",
                force_resend=False,
            )
            if res.get("status") == "sent":
                sent_count += 1
            elif res.get("status") == "failed":
                failed_count += 1
        except Exception:
            failed_count += 1
    db["claim_imports"].update_one(
        {"import_id": import_id},
        {
            "$set": {
                "email_sent_count": sent_count,
                "email_failed_count": failed_count,
                "email_dispatch_completed_at": datetime.now(timezone.utc),
            }
        },
    )


def _await_concurrent_import_result(db: Database, idem_key: str) -> dict[str, Any]:
    """Wait for an in-flight concurrent import (including ZIP evidence analysis) with the same idempotency_key to settle."""
    for _ in range(400):
        doc = db["claim_imports"].find_one({"idempotency_key": idem_key})
        if doc and doc.get("status") != "processing":
            return serialize_doc(doc) or {}
        time.sleep(0.15)
    doc = db["claim_imports"].find_one({"idempotency_key": idem_key})
    if doc and doc.get("status") != "processing":
        return serialize_doc(doc) or {}
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Concurrent bulk import with the same preview is still processing. Refresh shortly.",
    )


def execute_bulk_import(
    db: Database,
    *,
    preview_id: str,
    idempotency_key: str | None,
    actor: dict[str, Any],
    schedule_batch_emails: Any | None = None,
) -> dict[str, Any]:
    preview = db["claim_import_previews"].find_one({"preview_id": preview_id})
    if not preview:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import preview not found or expired.")
    if preview["uploaded_by_user_code"] != actor["user_code"] and actor.get("role") not in ("admin", "System Administrator"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to confirm this import preview.")

    exp = preview.get("expires_at")
    now = datetime.now(timezone.utc)
    if isinstance(exp, datetime):
        exp_utc = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
        if exp_utc <= now:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Import preview expired. Please re-upload the Excel file.")

    valid_records = preview.get("valid_records") or []
    if not valid_records:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No valid claims available to import.")

    idem_key = (idempotency_key or preview_id).strip()
    existing_import = db["claim_imports"].find_one({"idempotency_key": idem_key})
    if existing_import:
        if existing_import.get("status") == "processing":
            return _await_concurrent_import_result(db, idem_key)
        return serialize_doc(existing_import) or {}

    is_zip_package = bool(preview.get("is_zip_package", False))
    import_id = f"IMP-{uuid4().hex[:10].upper()}"
    skeleton = {
        "import_id": import_id,
        "preview_id": preview_id,
        "idempotency_key": idem_key,
        "filename": preview["filename"],
        "is_zip_package": is_zip_package,
        "uploaded_by_user_code": actor["user_code"],
        "uploaded_by_email": actor["email"],
        "total_rows": preview["total_rows"],
        "valid_rows": preview["valid_rows"],
        "invalid_rows": preview["invalid_rows"],
        "duplicate_rows": preview["duplicate_rows"],
        "successful_count": 0,
        "failed_count": int(preview["invalid_rows"]),
        "images_imported_count": 0,
        "images_failed_count": 0,
        "assignments_completed": 0,
        "assignments_pending": 0,
        "email_sent_count": 0,
        "email_failed_count": 0,
        "status": "processing",
        "imported_claim_ids": [],
        "created_claim_summaries": [],
        "error_summary": [],
        "created_at": now,
        "completed_at": None,
    }
    try:
        db["claim_imports"].insert_one(skeleton)
    except DuplicateKeyError:
        return _await_concurrent_import_result(db, idem_key)

    eligible_agents = find_eligible_delivery_agents(db)
    created_claims: list[dict[str, Any]] = []
    imported_claim_ids: list[str] = []
    runtime_failures: list[str] = []
    assignments_completed = 0
    assignments_pending = 0
    images_imported_count = 0
    images_failed_count = 0
    assigned_claim_ids_for_email: list[str] = []

    try:
        for row in valid_records:
            created_cid: str | None = None
            attached_ev_ids: list[str] = []
            assigned_dlv_for_row: str | None = None
            try:
                cust_id = _ensure_customer_for_row(db, row, actor, now)
                prod_doc = _ensure_product_for_row(db, row)
                ord_id = _ensure_order_for_row(db, row, cust_id, prod_doc, actor, now)

                created = create_and_assign_claim_record(
                    db,
                    customer_id=cust_id,
                    order_id=ord_id,
                    product_sku=prod_doc["sku"],
                    return_reason_category=row["return_reason_category"],
                    return_reason_text=row["return_reason_text"],
                    refund_amount_inr=row["refund_amount_inr"],
                    courier_inbound_weight_grams=row.get("courier_inbound_weight_grams"),
                    return_request_date=row.get("return_request_date"),
                    external_request_id=row.get("external_request_id"),
                    explicit_order_id_provided=bool(row.get("order_id")),
                    assigned_analyst=actor["email"],
                    actor=actor,
                    is_synthetic=True,
                    creation_source="zip_bulk_import" if is_zip_package else "excel_bulk_import",
                    import_id=import_id,
                    eligible_agents_pool=eligible_agents,
                    defer_email_dispatch=True,
                    emit_sse=False,
                )
                created_cid = str(created["claim_id"])
                assigned_dlv_for_row = created.get("assigned_delivery_agent_id")

                # Attach matched customer-submitted evidence files cleanly inside permanent storage
                for ev_spec in row.get("staged_evidence") or []:
                    staged_path = Path(str(ev_spec.get("staged_path") or ""))
                    if not staged_path.is_file():
                        raise RuntimeError(
                            f"Staged evidence image '{ev_spec.get('filename')}' missing or expired before confirmation."
                        )
                    raw_img = staged_path.read_bytes()
                    ev_doc = persist_verified_evidence_file(
                        db,
                        claim=created,
                        raw=raw_img,
                        orig_filename=str(ev_spec.get("filename") or "customer_evidence.jpg"),
                        actor=actor,
                        evidence_category="customer_submitted_evidence",
                        evidence_source="customer_submitted_bulk_import",
                        uploaded_by_role="Customer (Imported by Analyst)",
                        analyst_note="",
                        evidence_description=ev_spec.get("evidence_description") or row.get("evidence_description"),
                        import_id=import_id,
                        allowed_formats={"JPEG", "PNG", "WEBP"},
                    )
                    attached_ev_ids.append(str(ev_doc["evidence_id"]))

                images_imported_count += len(attached_ev_ids)
                imported_claim_ids.append(created_cid)
                if assigned_dlv_for_row:
                    assignments_completed += 1
                    assigned_claim_ids_for_email.append(created_cid)
                else:
                    assignments_pending += 1

                created_claims.append({
                    "claim_id": created_cid,
                    "order_id": ord_id,
                    "customer_id": cust_id,
                    "product_sku": prod_doc["sku"],
                    "status": created.get("status"),
                    "assignment_status": created.get("assignment_status"),
                    "assigned_delivery_agent_id": assigned_dlv_for_row,
                    "delivery_agent_name": created.get("delivery_agent_name"),
                    "evidence_count": len(attached_ev_ids),
                    "evidence_ids": list(attached_ev_ids),
                })
            except HTTPException as exc:
                if created_cid:
                    remove_evidence_records_and_files(db, attached_ev_ids)
                    db["return_claims"].delete_one({"claim_id": created_cid})
                    db["assignment_history"].delete_many({"claim_id": created_cid})
                if row.get("staged_evidence"):
                    images_failed_count += len(row.get("staged_evidence") or [])
                runtime_failures.append(f"Row {row['row_number']}: {exc.detail}")
            except Exception as exc:
                if created_cid:
                    remove_evidence_records_and_files(db, attached_ev_ids)
                    db["return_claims"].delete_one({"claim_id": created_cid})
                    db["assignment_history"].delete_many({"claim_id": created_cid})
                if row.get("staged_evidence"):
                    images_failed_count += len(row.get("staged_evidence") or [])
                runtime_failures.append(f"Row {row['row_number']}: {exc}")
    finally:
        cleanup_preview_staging(preview_id)

    # Emit role-scoped SSE notifications cleanly
    for item in created_claims:
        publish_workflow_event(
            "claim_created",
            item["claim_id"],
            claim_status=item.get("status"),
            assigned_delivery_agent_id=item.get("assigned_delivery_agent_id"),
            extra={"import_id": import_id},
        )
    publish_workflow_event(
        "claims_bulk_imported",
        imported_claim_ids[0] if imported_claim_ids else import_id,
        claim_status="DELIVERY_AGENT_ASSIGNED" if assignments_completed else "NEW",
        assigned_delivery_agent_id=None,
        extra={"import_id": import_id, "count": len(imported_claim_ids)},
    )

    if assigned_claim_ids_for_email and schedule_batch_emails:
        actor_snap = {"user_code": actor["user_code"], "email": actor["email"]}
        schedule_batch_emails(import_id, assigned_claim_ids_for_email, actor_snap)

    final_status = "completed"
    if not imported_claim_ids and (preview["invalid_rows"] + preview["duplicate_rows"] + len(runtime_failures)) > 0:
        final_status = "failed"
    elif preview["invalid_rows"] > 0 or preview["duplicate_rows"] > 0 or runtime_failures:
        final_status = "completed_with_warnings"

    done_at = datetime.now(timezone.utc)
    error_summary = runtime_failures[:20]
    db["claim_imports"].update_one(
        {"import_id": import_id},
        {
            "$set": {
                "successful_count": len(imported_claim_ids),
                "failed_count": int(preview["invalid_rows"]) + len(runtime_failures),
                "images_imported_count": images_imported_count,
                "images_failed_count": images_failed_count,
                "assignments_completed": assignments_completed,
                "assignments_pending": assignments_pending,
                "status": final_status,
                "imported_claim_ids": imported_claim_ids,
                "created_claim_summaries": created_claims,
                "error_summary": error_summary,
                "completed_at": done_at,
            }
        },
    )

    record_audit_event(
        db,
        actor_id=actor["user_code"],
        actor_email=actor["email"],
        event_type="BULK_CLAIM_IMPORT_COMPLETED",
        record_ref=import_id,
        details={
            "filename": preview["filename"],
            "is_zip_package": is_zip_package,
            "total_rows": preview["total_rows"],
            "successful_count": len(imported_claim_ids),
            "failed_count": int(preview["invalid_rows"]) + len(runtime_failures),
            "duplicate_rows": preview["duplicate_rows"],
            "images_imported_count": images_imported_count,
            "images_failed_count": images_failed_count,
            "assignments_completed": assignments_completed,
            "assignments_pending": assignments_pending,
        },
        is_synthetic=True,
    )

    final_doc = db["claim_imports"].find_one({"import_id": import_id})
    return serialize_doc(final_doc) or {}


def list_bulk_import_history(db: Database, *, actor: dict[str, Any], limit: int = 30) -> list[dict[str, Any]]:
    query: dict[str, Any] = {}
    if actor.get("role") not in ("admin", "System Administrator"):
        query["uploaded_by_user_code"] = actor["user_code"]
    docs = list(db["claim_imports"].find(query).sort("created_at", DESCENDING).limit(limit))
    return [serialize_doc(d) for d in docs]
