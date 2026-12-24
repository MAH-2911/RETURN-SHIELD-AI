from datetime import date, datetime, timezone
import hashlib
from typing import Any
from uuid import uuid4
from pymongo import ASCENDING
from pymongo.database import Database


def normalize_claim_date(value: Any) -> str:
    """Normalize optional return_request_date into canonical YYYY-MM-DD (or empty string)."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raw = str(value).strip()
    if not raw:
        return ""
    # Accept ISO timestamps like 2026-12-18T10:20:30+00:00 -> YYYY-MM-DD
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        return raw[:10]
    return raw.lower()


def normalize_claim_text(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())


def compute_canonical_claim_fingerprint(
    *,
    customer_id: str,
    order_id: str,
    product_sku: str,
    return_reason_category: str,
    return_reason_text: str,
    refund_amount_inr: float,
    return_request_date: Any = None,
    external_request_id: str | None = None,
) -> str:
    """
    Deterministic SHA-256 fingerprint representing canonical business identity of a return claim.
    - When external_request_id is supplied, distinguishes explicit separate return requests on the same order/SKU.
    - Otherwise combines normalized customer, order, SKU, category, description, refund amount, and request date.
    """
    cust_norm = str(customer_id or "").strip().upper()
    ord_norm = str(order_id or "").strip().upper()
    sku_norm = str(product_sku or "").strip().upper()
    ext_norm = str(external_request_id or "").strip().upper()

    if ext_norm:
        raw_payload = f"EXT|{cust_norm}|{ord_norm}|{sku_norm}|{ext_norm}"
    else:
        cat_norm = normalize_claim_text(return_reason_category)
        txt_norm = normalize_claim_text(return_reason_text)
        amt_norm = f"{round(float(refund_amount_inr or 0.0), 2):.2f}"
        date_norm = normalize_claim_date(return_request_date)
        raw_payload = f"CAN|{cust_norm}|{ord_norm}|{sku_norm}|{cat_norm}|{txt_norm}|{amt_norm}|{date_norm}"

    return hashlib.sha256(raw_payload.encode("utf-8")).hexdigest()


def compute_content_fingerprint(
    *,
    customer_id: str,
    product_sku: str,
    return_reason_category: str,
    return_reason_text: str,
    refund_amount_inr: float,
    return_request_date: Any = None,
    external_request_id: str | None = None,
) -> str:
    """Secondary fingerprint omitting order_id so auto-generated-order bulk uploads still catch repeats."""
    return compute_canonical_claim_fingerprint(
        customer_id=customer_id,
        order_id="",
        product_sku=product_sku,
        return_reason_category=return_reason_category,
        return_reason_text=return_reason_text,
        refund_amount_inr=refund_amount_inr,
        return_request_date=return_request_date,
        external_request_id=external_request_id,
    )


def migrate_canonical_claim_fingerprints(db: Database) -> dict[str, Any]:
    """
    Non-destructively backfill canonical claim_fingerprint & content_fingerprint across existing return_claims.
    Historical duplicate records are NEVER deleted: the earliest record holds fingerprint_enforced=True,
    while any pre-existing duplicates are flagged historical_duplicate_conflict=True and logged to
    claim_duplicate_reports so the partial unique index applies safely to all active/future claims.
    """
    claims_col = db["return_claims"]
    docs = list(claims_col.find({}).sort("created_at", ASCENDING))

    seen_enforced: dict[str, str] = {}
    for d in docs:
        if d.get("claim_fingerprint") and d.get("fingerprint_enforced") is True:
            seen_enforced[str(d["claim_fingerprint"])] = str(d.get("claim_id") or "")

    conflicts: list[dict[str, Any]] = []
    migrated_count = 0

    for d in docs:
        fp = d.get("claim_fingerprint") or compute_canonical_claim_fingerprint(
            customer_id=str(d.get("customer_id") or ""),
            order_id=str(d.get("order_id") or ""),
            product_sku=str(d.get("product_sku") or ""),
            return_reason_category=str(d.get("return_reason_category") or ""),
            return_reason_text=str(d.get("return_reason_text") or ""),
            refund_amount_inr=float(d.get("refund_amount_inr") or 0.0),
            return_request_date=d.get("return_request_date"),
            external_request_id=d.get("external_request_id"),
        )
        cfp = d.get("content_fingerprint") or compute_content_fingerprint(
            customer_id=str(d.get("customer_id") or ""),
            product_sku=str(d.get("product_sku") or ""),
            return_reason_category=str(d.get("return_reason_category") or ""),
            return_reason_text=str(d.get("return_reason_text") or ""),
            refund_amount_inr=float(d.get("refund_amount_inr") or 0.0),
            return_request_date=d.get("return_request_date"),
            external_request_id=d.get("external_request_id"),
        )

        existing_fp_field = d.get("claim_fingerprint")
        existing_enforced = d.get("fingerprint_enforced")
        if existing_fp_field and existing_enforced is not None and d.get("content_fingerprint"):
            continue

        claim_id = str(d.get("claim_id") or "")
        primary_claim = seen_enforced.get(fp)
        if primary_claim and primary_claim != claim_id:
            enforced = False
            conflict = True
            conflicts.append({
                "duplicate_claim_id": claim_id,
                "primary_claim_id": primary_claim,
                "customer_id": d.get("customer_id"),
                "order_id": d.get("order_id"),
                "product_sku": d.get("product_sku"),
                "claim_fingerprint": fp,
            })
        else:
            seen_enforced[fp] = claim_id
            enforced = True
            conflict = bool(d.get("historical_duplicate_conflict", False))

        claims_col.update_one(
            {"_id": d["_id"]},
            {
                "$set": {
                    "claim_fingerprint": fp,
                    "content_fingerprint": cfp,
                    "fingerprint_enforced": enforced,
                    "historical_duplicate_conflict": conflict,
                }
            },
        )
        migrated_count += 1

    if conflicts:
        db["claim_duplicate_reports"].insert_one({
            "report_id": f"DUP-{uuid4().hex[:8].upper()}",
            "generated_at": datetime.now(timezone.utc),
            "total_conflicts_detected": len(conflicts),
            "action_taken": "preserved_historical_records_flagged_non_enforced",
            "conflicts": conflicts,
        })

    return {"migrated": migrated_count, "historical_conflicts": len(conflicts)}
