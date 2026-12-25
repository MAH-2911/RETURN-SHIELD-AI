import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
from PIL import Image, ImageDraw
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.agents.orchestrator import run_full_investigation
from app.audit.logger import record_audit_event
from app.core.config import get_settings
from app.core.security import hash_password
from app.core.workflow import migrate_legacy_workflow_data
from app.cv.evidence import analyze_image_evidence, ensure_catalog_reference_image
from app.database.mongodb import ensure_indexes

logger = logging.getLogger(__name__)


def _create_synthetic_evidence_image(path: Path, title: str, variant: str = "match") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (640, 480), color=(244, 245, 247) if variant == "match" else (232, 224, 220))
    draw = ImageDraw.Draw(img)
    if variant == "match":
        draw.rectangle([90, 70, 550, 410], outline=(49, 95, 145), width=4, fill=(255, 255, 255))
        draw.ellipse([210, 120, 430, 340], outline=(32, 40, 51), width=6, fill=(235, 240, 247))
        draw.rectangle([260, 170, 380, 290], fill=(49, 95, 145))
        draw.text((115, 85), title[:36], fill=(32, 40, 51))
    elif variant == "empty_box":
        draw.rectangle([80, 60, 560, 420], outline=(168, 62, 67), width=5, fill=(248, 240, 240))
        draw.line([(80, 60), (560, 420)], fill=(198, 91, 75), width=4)
        draw.line([(560, 60), (80, 420)], fill=(198, 91, 75), width=4)
        draw.text((140, 220), f"EMPTY CARTON · {title[:24]}", fill=(139, 45, 50))
    else:
        # Mismatched / generic swap image
        draw.rectangle([130, 110, 510, 370], outline=(183, 129, 50), width=5, fill=(252, 247, 236))
        draw.polygon([(320, 130), (470, 340), (170, 340)], fill=(183, 129, 50))
        draw.text((145, 125), f"SUBMITTED · {title[:26]}", fill=(32, 40, 51))
    img.save(path, format="PNG")
    return path


def seed_database(db: Database, force_reset: bool = False) -> dict[str, Any]:
    ensure_indexes(db)
    settings = get_settings()

    if not force_reset and db["users"].count_documents({}) > 0 and db["return_claims"].count_documents({}) > 0:
        return {"seeded": False, "reason": "Database already populated"}

    if force_reset:
        for name in [
            "users", "customers", "orders", "products", "return_claims",
            "evidence", "investigations", "agent_executions", "risk_assessments",
            "fraud_relationships", "policies", "analyst_decisions", "audit_logs",
            "notifications", "model_metadata", "system_config", "email_deliveries",
            "delivery_feedback", "supervisor_decisions", "assignment_history",
        ]:
            db[name].delete_many({})

    now = datetime.now(timezone.utc)

    # 1. Users (Argon2id hashed)
    users = [
        {
            "user_code": "USR-ADMIN-01",
            "full_name": "Siddharth Rao",
            "email": "admin@returnshield.in",
            "password_hash": hash_password("Admin@1234"),
            "role": "System Administrator",
            "is_active": True,
            "last_login": now - timedelta(hours=3),
            "created_at": now - timedelta(days=360),
        },
        {
            "user_code": "USR-ANANYA-04",
            "full_name": "Ananya Sharma",
            "email": "ananya.sharma@returnshield.in",
            "password_hash": hash_password("Analyst@1234"),
            "role": "Senior Fraud Analyst",
            "is_active": True,
            "last_login": now - timedelta(hours=1),
            "created_at": now - timedelta(days=300),
        },
        {
            "user_code": "USR-VIKRAM-01",
            "full_name": "Vikram Nair",
            "email": "vikram.nair@returnshield.in",
            "password_hash": hash_password("Supervisor@1234"),
            "role": "Investigation Supervisor",
            "is_active": True,
            "last_login": now - timedelta(hours=2),
            "created_at": now - timedelta(days=340),
        },
        {
            "user_code": "USR-RHEA-07",
            "full_name": "Rhea Kulkarni",
            "email": "rhea.kulkarni@returnshield.in",
            "password_hash": hash_password("Analyst@1234"),
            "role": "Fraud Analyst",
            "is_active": True,
            "email_verified": True,
            "last_login": now - timedelta(days=1),
            "created_at": now - timedelta(days=210),
        },
    ]
    # Preserve existing users and any administrator-updated employee emails/credentials
    for user_doc in users:
        existing_user = db["users"].find_one(
            {"$or": [{"user_code": user_doc["user_code"]}, {"email": user_doc["email"]}]},
            {"_id": 1},
        )
        if existing_user is None:
            try:
                db["users"].insert_one(user_doc)
            except DuplicateKeyError:
                pass
    # Provision initial Delivery Agent solely from environment configuration when none exists
    ensure_delivery_agents(db)

    # 2. Policies
    policies = [
        {
            "version": "POL-v4.2",
            "description": "Active Q4 2026 Indian E-Commerce Return Fraud Policy",
            "is_active": True,
            "effective_from": now - timedelta(days=14),
            "updated_by": "vikram.nair@returnshield.in",
            "weights": {
                "behavioral_anomalies": 25,
                "graph_relationship_risk": 25,
                "visual_evidence_mismatch": 25,
                "return_frequency_velocity": 15,
                "claim_order_inconsistency": 10,
            },
            "thresholds": {
                "medium_risk_min": 30,
                "high_risk_min": 60,
                "critical_risk_min": 80,
                "high_value_claim_inr": 10000.0,
                "return_count_90d_trigger": 4,
                "return_ratio_trigger": 0.30,
                "default_return_window_days": 10,
                "min_orders_for_behavioral_baseline": 3,
            },
            "category_rules": [
                {"category": "Consumer Electronics", "return_window_days": 7, "require_photo_above_inr": 2500.0, "require_serial_check_above_inr": 15000.0, "baseline_return_rate": 0.062},
                {"category": "Smartwatches & Audio", "return_window_days": 7, "require_photo_above_inr": 2000.0, "require_serial_check_above_inr": 12000.0, "baseline_return_rate": 0.075},
                {"category": "Footwear & Apparel", "return_window_days": 14, "require_photo_above_inr": 4000.0, "require_serial_check_above_inr": 25000.0, "baseline_return_rate": 0.145},
                {"category": "Home Appliances", "return_window_days": 10, "require_photo_above_inr": 3000.0, "require_serial_check_above_inr": 15000.0, "baseline_return_rate": 0.058},
            ],
            "is_synthetic": True,
        },
        {
            "version": "POL-v4.1",
            "description": "Archived Q3 2026 Policy",
            "is_active": False,
            "effective_from": now - timedelta(days=75),
            "updated_by": "vikram.nair@returnshield.in",
            "weights": {
                "behavioral_anomalies": 25,
                "graph_relationship_risk": 25,
                "visual_evidence_mismatch": 25,
                "return_frequency_velocity": 15,
                "claim_order_inconsistency": 10,
            },
            "thresholds": {
                "medium_risk_min": 30,
                "high_risk_min": 60,
                "critical_risk_min": 80,
                "high_value_claim_inr": 12000.0,
                "return_count_90d_trigger": 4,
                "return_ratio_trigger": 0.30,
                "default_return_window_days": 10,
                "min_orders_for_behavioral_baseline": 3,
            },
            "category_rules": [],
            "is_synthetic": True,
        },
    ]
    if db["policies"].count_documents({}) == 0:
        db["policies"].insert_many(policies)
    else:
        for p in policies:
            if db["policies"].find_one({"version": p["version"]}, {"_id": 1}) is None:
                db["policies"].insert_one(p)

    # 3. Model Metadata
    if db["model_metadata"].count_documents({}) == 0:
        db["model_metadata"].insert_many([
            {
                "version": "rs-risk-ensemble-v2.14",
                "model_type": "Weighted 5-Factor Heuristic + IsolationForest",
                "dataset_version": "ds-synth-2026-12",
                "evaluated_at": now - timedelta(days=4),
                "is_active": True,
                "synthetic_benchmark": {
                    "is_synthetic_only": True,
                    "note": "Evaluated strictly on synthetic benchmark data; NOT real-world production fraud accuracy.",
                    "precision_pct": 89.7,
                    "recall_pct": 92.9,
                    "f1_pct": 91.2,
                    "tp": 78,
                    "fn": 6,
                    "fp": 9,
                    "tn": 1412,
                },
                "calibrated_probability_ready": False,
            },
            {
                "version": "rs-risk-ensemble-v2.13",
                "model_type": "Weighted 5-Factor Heuristic",
                "dataset_version": "ds-synth-2026-10",
                "evaluated_at": now - timedelta(days=56),
                "is_active": False,
                "synthetic_benchmark": {
                    "is_synthetic_only": True,
                    "note": "Archived synthetic benchmark.",
                    "precision_pct": 86.4,
                    "recall_pct": 91.5,
                    "f1_pct": 88.9,
                    "tp": 71,
                    "fn": 7,
                    "fp": 11,
                    "tn": 1390,
                },
                "calibrated_probability_ready": False,
            },
        ])

    # 4. Products (INR)
    products = [
        {"sku": "WH-400BLK", "name": "Wireless Headphones (WH-400BLK)", "category": "Smartwatches & Audio", "price_inr": 4999.0, "weight_grams": 380.0, "return_window_days": 7, "is_high_value": False, "expected_ocr_tokens": ["WH-400BLK", "OEM"], "is_synthetic": True},
        {"sku": "CAM-4K88", "name": "4K Mirrorless Camera Body", "category": "Consumer Electronics", "price_inr": 64500.0, "weight_grams": 1180.0, "return_window_days": 7, "is_high_value": True, "expected_ocr_tokens": ["CAM-4K88", "4K"], "is_synthetic": True},
        {"sku": "KB-MECH01", "name": "Mechanical Gaming Keyboard", "category": "Consumer Electronics", "price_inr": 8299.0, "weight_grams": 980.0, "return_window_days": 7, "is_high_value": False, "expected_ocr_tokens": ["KB-MECH01"], "is_synthetic": True},
        {"sku": "SW-AMOLED", "name": "AMOLED Fitness Smartwatch", "category": "Smartwatches & Audio", "price_inr": 14990.0, "weight_grams": 240.0, "return_window_days": 7, "is_high_value": True, "expected_ocr_tokens": ["SW-AMOLED"], "is_synthetic": True},
        {"sku": "SHOE-RUN9", "name": "Running Shoes (Size UK 9)", "category": "Footwear & Apparel", "price_inr": 3499.0, "weight_grams": 740.0, "return_window_days": 14, "is_high_value": False, "expected_ocr_tokens": ["SHOE-RUN9", "UK9"], "is_synthetic": True},
        {"sku": "DOCK-USBC", "name": "USB-C Docking Station", "category": "Consumer Electronics", "price_inr": 6750.0, "weight_grams": 340.0, "return_window_days": 7, "is_high_value": False, "expected_ocr_tokens": ["DOCK-USBC"], "is_synthetic": True},
        {"sku": "EB-PRO2", "name": "Noise-Cancelling Earbuds Pro", "category": "Smartwatches & Audio", "price_inr": 5499.0, "weight_grams": 180.0, "return_window_days": 7, "is_high_value": False, "expected_ocr_tokens": ["EB-PRO2"], "is_synthetic": True},
        {"sku": "APPL-AIR", "name": "HEPA Smart Air Purifier", "category": "Home Appliances", "price_inr": 11990.0, "weight_grams": 4200.0, "return_window_days": 10, "is_high_value": True, "expected_ocr_tokens": ["APPL-AIR"], "is_synthetic": True},
    ]
    for p in products:
        if db["products"].find_one({"sku": p["sku"]}, {"_id": 1}) is None:
            db["products"].insert_one(p)
    catalog_dir = Path(settings.CATALOG_IMG_DIR)
    for p in products:
        ensure_catalog_reference_image(catalog_dir, p["sku"], p["name"], p["expected_ocr_tokens"])

    # 5. Customers (Synthetic Indian e-commerce profiles)
    customers = [
        {"customer_id": "CUST-1048", "full_name": "Rohan Deshmukh", "email": "rohan.deshmukh@example.in", "phone_masked": "+91-98XXXX4120", "city": "Pune", "pin_code": "411038", "address_line": "Flat 402, Paud Road, Kothrud", "upi_verified": True, "device_ids": ["DEV-44109"], "ip_addresses": ["103.42.88.19"], "created_at": now - timedelta(days=420), "is_synthetic": True},
        {"customer_id": "CUST-1402", "full_name": "Karan Malhotra", "email": "karan.malhotra@example.in", "phone_masked": "+91-97XXXX3310", "city": "Pune", "pin_code": "411038", "address_line": "Lane 3, Karve Nagar", "upi_verified": False, "device_ids": ["DEV-44109", "DEV-88412"], "ip_addresses": ["103.42.88.19"], "created_at": now - timedelta(days=260), "is_synthetic": True},
        {"customer_id": "CUST-2219", "full_name": "Arjun Mehta", "email": "arjun.mehta@example.in", "phone_masked": "+91-99XXXX8821", "city": "Mumbai", "pin_code": "400053", "address_line": "Andheri West, Link Road", "upi_verified": False, "device_ids": ["DEV-88412"], "ip_addresses": ["49.36.112.44"], "created_at": now - timedelta(days=190), "is_synthetic": True},
        {"customer_id": "CUST-1892", "full_name": "Neha Verma", "email": "neha.verma@example.in", "phone_masked": "+91-96XXXX7712", "city": "Bengaluru", "pin_code": "560034", "address_line": "Koramangala 4th Block", "upi_verified": True, "device_ids": ["DEV-51204"], "ip_addresses": ["106.51.74.12"], "created_at": now - timedelta(days=310), "is_synthetic": True},
        {"customer_id": "CUST-0943", "full_name": "Kabir Joshi", "email": "kabir.joshi@example.in", "phone_masked": "+91-98XXXX1104", "city": "Hyderabad", "pin_code": "500081", "address_line": "Madhapur, Hitech City", "upi_verified": True, "device_ids": ["DEV-33910"], "ip_addresses": ["183.82.11.90"], "created_at": now - timedelta(days=280), "is_synthetic": True},
        {"customer_id": "CUST-0412", "full_name": "Priya Nair", "email": "priya.nair@example.in", "phone_masked": "+91-94XXXX5501", "city": "Chennai", "pin_code": "600020", "address_line": "Adyar, Gandhi Nagar", "upi_verified": True, "device_ids": ["DEV-10294"], "ip_addresses": ["117.193.44.8"], "created_at": now - timedelta(days=520), "is_synthetic": True},
        {"customer_id": "CUST-1530", "full_name": "Aditya Iyer", "email": "aditya.iyer@example.in", "phone_masked": "+91-98XXXX6643", "city": "Bengaluru", "pin_code": "560038", "address_line": "Indiranagar 100ft Road", "upi_verified": True, "device_ids": ["DEV-61820"], "ip_addresses": ["106.51.74.12"], "created_at": now - timedelta(days=240), "is_synthetic": True},
        {"customer_id": "CUST-2301", "full_name": "Meera Krishnan", "email": "meera.k@example.in", "phone_masked": "+91-95XXXX2219", "city": "Kochi", "pin_code": "682016", "address_line": "Panampilly Nagar", "upi_verified": True, "device_ids": ["DEV-77101"], "ip_addresses": ["117.204.19.33"], "created_at": now - timedelta(days=390), "is_synthetic": True},
        {"customer_id": "CUST-2305", "full_name": "Devansh Patel", "email": "devansh.p@example.in", "phone_masked": "+91-98XXXX9081", "city": "Ahmedabad", "pin_code": "380015", "address_line": "Satellite Road", "upi_verified": True, "device_ids": ["DEV-77105"], "ip_addresses": ["103.240.12.55"], "created_at": now - timedelta(days=330), "is_synthetic": True},
        {"customer_id": "CUST-2311", "full_name": "Sneha Gupta", "email": "sneha.g@example.in", "phone_masked": "+91-99XXXX3042", "city": "New Delhi", "pin_code": "110016", "address_line": "Hauz Khas Enclave", "upi_verified": True, "device_ids": ["DEV-77111"], "ip_addresses": ["122.161.48.21"], "created_at": now - timedelta(days=410), "is_synthetic": True},
        {"customer_id": "CUST-2318", "full_name": "Vikash Singh", "email": "vikash.s@example.in", "phone_masked": "+91-97XXXX6128", "city": "Jaipur", "pin_code": "302019", "address_line": "Vaishali Nagar", "upi_verified": True, "device_ids": ["DEV-88412"], "ip_addresses": ["49.36.112.44"], "created_at": now - timedelta(days=120), "is_synthetic": True},
        {"customer_id": "CUST-2410", "full_name": "Tanvi Kulkarni", "email": "tanvi.k@example.in", "phone_masked": "+91-98XXXX7788", "city": "Pune", "pin_code": "411004", "address_line": "Deccan Gymkhana", "upi_verified": True, "device_ids": ["DEV-91002"], "ip_addresses": ["103.55.10.4"], "created_at": now - timedelta(days=25), "is_synthetic": True},
    ]
    for cust_doc in customers:
        if db["customers"].find_one({"customer_id": cust_doc["customer_id"]}, {"_id": 1}) is None:
            db["customers"].insert_one(cust_doc)

    # 6. Orders (enough history per customer for Isolation Forest + 1 insufficient-history customer CUST-2410)
    orders: list[dict[str, Any]] = []
    ord_counter = 8500

    def add_order(cid: str, sku: str, days_ago_ordered: int, days_ago_delivered: int, val: float, weight: float, oid_override: str | None = None) -> str:
        nonlocal ord_counter
        ord_counter += 1
        oid = oid_override or f"ORD-{ord_counter}"
        cust = next(c for c in customers if c["customer_id"] == cid)
        orders.append({
            "order_id": oid,
            "customer_id": cid,
            "sku": sku,
            "quantity": 1,
            "order_value_inr": val,
            "payment_method": "UPI",
            "ordered_at": now - timedelta(days=days_ago_ordered),
            "delivered_at": now - timedelta(days=days_ago_delivered),
            "outbound_weight_grams": weight,
            "shipping_city": cust["city"],
            "shipping_pin": cust["pin_code"],
            "is_synthetic": True,
        })
        return oid

    # Showcase orders matching Stitch designs
    add_order("CUST-1048", "WH-400BLK", 5, 3, 4999.0, 380.0, "ORD-9041")
    add_order("CUST-1048", "EB-PRO2", 56, 53, 3299.0, 180.0, "ORD-8120")
    add_order("CUST-1048", "EB-PRO2", 104, 100, 5499.0, 180.0, "ORD-7645")
    for d in [18, 28, 42, 65, 80, 95, 115, 135, 160, 190, 220]:
        add_order("CUST-1048", "SHOE-RUN9", d, d - 2, 3499.0, 740.0)

    add_order("CUST-2219", "CAM-4K88", 4, 2, 64500.0, 1180.0, "ORD-9118")
    for d in [15, 30, 48, 70, 95]:
        add_order("CUST-2219", "SW-AMOLED", d, d - 2, 14990.0, 240.0)

    add_order("CUST-1892", "KB-MECH01", 6, 4, 8299.0, 980.0, "ORD-8977")
    for d in [20, 35, 50, 75, 100, 130]:
        add_order("CUST-1892", "DOCK-USBC", d, d - 2, 6750.0, 340.0)

    add_order("CUST-0943", "SW-AMOLED", 7, 5, 14990.0, 240.0, "ORD-8890")
    for d in [22, 40, 62, 85, 120, 150, 180]:
        add_order("CUST-0943", "WH-400BLK", d, d - 2, 4999.0, 380.0)

    add_order("CUST-0412", "SHOE-RUN9", 8, 5, 3499.0, 740.0, "ORD-8714")
    for d in [20, 38, 55, 72, 90, 110, 140, 170, 200, 230, 260, 290, 310]:
        add_order("CUST-0412", "SHOE-RUN9", d, d - 2, 3499.0, 740.0)

    add_order("CUST-1530", "DOCK-USBC", 8, 6, 6750.0, 340.0, "ORD-8692")
    for d in [25, 45, 70, 105, 145]:
        add_order("CUST-1530", "KB-MECH01", d, d - 2, 8299.0, 980.0)

    add_order("CUST-1402", "CAM-4K88", 62, 60, 64500.0, 1180.0, "ORD-7401")
    for d in [75, 92, 120, 150]:
        add_order("CUST-1402", "APPL-AIR", d, d - 3, 11990.0, 4200.0)

    for cid in ["CUST-2301", "CUST-2305", "CUST-2311", "CUST-2318"]:
        for idx, d in enumerate([10, 25, 45, 70, 95, 130]):
            add_order(cid, "APPL-AIR" if idx == 0 else "SHOE-RUN9", d, d - 2, 11990.0 if idx == 0 else 3499.0, 740.0)

    # CUST-2410 has only 2 orders -> triggers Insufficient History (<3 orders) guardrail
    add_order("CUST-2410", "EB-PRO2", 6, 4, 5499.0, 180.0, "ORD-9150")
    add_order("CUST-2410", "SHOE-RUN9", 18, 15, 3499.0, 740.0)

    for ord_doc in orders:
        if db["orders"].find_one({"order_id": ord_doc["order_id"]}, {"_id": 1}) is None:
            db["orders"].insert_one(ord_doc)

    # 7. Explicit fraud relationships
    if db["fraud_relationships"].count_documents({}) == 0:
        db["fraud_relationships"].insert_many([
            {"source_id": "CUST-1048", "target_id": "DEV-44109", "relation_type": "SHARED_DEVICE", "cluster_id": "Cluster #14", "notes": "Auth log within 14d", "is_synthetic": True},
            {"source_id": "CUST-1402", "target_id": "DEV-44109", "relation_type": "SHARED_DEVICE", "cluster_id": "Cluster #14", "notes": "Prior confirmed fraud account", "is_synthetic": True},
            {"source_id": "CUST-2219", "target_id": "DEV-88412", "relation_type": "SHARED_DEVICE", "cluster_id": "Cluster #2", "notes": "Shared mobile device", "is_synthetic": True},
            {"source_id": "CUST-2318", "target_id": "DEV-88412", "relation_type": "SHARED_DEVICE", "cluster_id": "Cluster #2", "notes": "Shared mobile device", "is_synthetic": True},
        ])

    # 8. Seed Return Claims
    claims_seed = [
        # Prior closed fraud claim for CUST-1402 so graph risk flags CUST-1048's link
        {
            "claim_id": "CLM-1640",
            "customer_id": "CUST-1402",
            "order_id": "ORD-7401",
            "product_sku": "CAM-4K88",
            "product_name": "4K Mirrorless Camera Body",
            "return_reason_category": "Wrong Item / Counterfeit",
            "return_reason_text": "Customer returned brick-weight dummy housing instead of camera body.",
            "refund_amount_inr": 64500.0,
            "courier_inbound_weight_grams": 420.0,
            "status": "Confirmed Fraud",
            "assigned_analyst": "vikram.nair@returnshield.in",
            "created_at": now - timedelta(days=58),
            "updated_at": now - timedelta(days=56),
            "is_synthetic": True,
        },
        # Historical claims for CUST-1048 (gives 35.7% return rate & text similarity)
        {
            "claim_id": "CLM-1904",
            "customer_id": "CUST-1048",
            "order_id": "ORD-8120",
            "product_sku": "EB-PRO2",
            "product_name": "Noise-Cancelling Earbuds Pro",
            "return_reason_category": "Damaged in Transit",
            "return_reason_text": "Product damaged during delivery; hinge cracked and cable missing.",
            "refund_amount_inr": 3299.0,
            "courier_inbound_weight_grams": 175.0,
            "status": "Approved Legitimate",
            "assigned_analyst": "ananya.sharma@returnshield.in",
            "created_at": now - timedelta(days=51),
            "updated_at": now - timedelta(days=50),
            "is_synthetic": True,
        },
        {
            "claim_id": "CLM-1788",
            "customer_id": "CUST-1048",
            "order_id": "ORD-7645",
            "product_sku": "EB-PRO2",
            "product_name": "Noise-Cancelling Earbuds Pro",
            "return_reason_category": "Missing Accessories",
            "return_reason_text": "Charging case missing inside sealed pack upon opening.",
            "refund_amount_inr": 5499.0,
            "courier_inbound_weight_grams": 160.0,
            "status": "Closed Inconclusive",
            "assigned_analyst": "ananya.sharma@returnshield.in",
            "created_at": now - timedelta(days=98),
            "updated_at": now - timedelta(days=95),
            "is_synthetic": True,
        },
        {
            "claim_id": "CLM-1812",
            "customer_id": "CUST-1048",
            "order_id": orders[4]["order_id"],
            "product_sku": "SHOE-RUN9",
            "product_name": "Running Shoes (Size UK 9)",
            "return_reason_category": "Size / Fit Issue",
            "return_reason_text": "Running shoes slightly tight on toe box.",
            "refund_amount_inr": 3499.0,
            "courier_inbound_weight_grams": 735.0,
            "status": "Approved Legitimate",
            "assigned_analyst": "rhea.kulkarni@returnshield.in",
            "created_at": now - timedelta(days=26),
            "updated_at": now - timedelta(days=24),
            "is_synthetic": True,
        },
        # Flagship Showcase Claim CLM-2085
        {
            "claim_id": "CLM-2085",
            "customer_id": "CUST-1048",
            "order_id": "ORD-9041",
            "product_sku": "WH-400BLK",
            "product_name": "Wireless Headphones (WH-400BLK)",
            "return_reason_category": "Damaged in Transit",
            "return_reason_text": "Product damaged during delivery; hinge cracked and cable missing.",
            "refund_amount_inr": 4999.0,
            "courier_inbound_weight_grams": None,
            "status": "Pending Analyst Review",
            "assigned_analyst": "ananya.sharma@returnshield.in",
            "assigned_delivery_agent_id": "USR-DLV-01",
            "created_at": now - timedelta(hours=12),
            "updated_at": now - timedelta(hours=12),
            "is_synthetic": True,
        },
        # Critical Empty Box Claim CLM-2091
        {
            "claim_id": "CLM-2091",
            "customer_id": "CUST-2219",
            "order_id": "ORD-9118",
            "product_sku": "CAM-4K88",
            "product_name": "4K Mirrorless Camera Body",
            "return_reason_category": "Empty Box Received",
            "return_reason_text": "Empty box received upon opening parcel at doorstep.",
            "refund_amount_inr": 64500.0,
            "courier_inbound_weight_grams": 210.0,
            "status": "Escalated to Supervisor",
            "assigned_analyst": "vikram.nair@returnshield.in",
            "created_at": now - timedelta(hours=6),
            "updated_at": now - timedelta(hours=6),
            "is_synthetic": True,
        },
        # High Risk Swap Claim CLM-2079
        {
            "claim_id": "CLM-2079",
            "customer_id": "CUST-1892",
            "order_id": "ORD-8977",
            "product_sku": "KB-MECH01",
            "product_name": "Mechanical Gaming Keyboard",
            "return_reason_category": "Wrong Item / Counterfeit",
            "return_reason_text": "Wrong model inside sealed pack; generic membrane keyboard enclosed.",
            "refund_amount_inr": 8299.0,
            "courier_inbound_weight_grams": 540.0,
            "status": "Awaiting Evidence",
            "assigned_analyst": "rhea.kulkarni@returnshield.in",
            "created_at": now - timedelta(days=1),
            "updated_at": now - timedelta(days=1),
            "is_synthetic": True,
        },
        # Medium Risk CLM-2074
        {
            "claim_id": "CLM-2074",
            "customer_id": "CUST-0943",
            "order_id": "ORD-8890",
            "product_sku": "SW-AMOLED",
            "product_name": "AMOLED Fitness Smartwatch",
            "return_reason_category": "Defective / Not Working",
            "return_reason_text": "Battery drain defect; watch drops from 100% to 15% in four hours.",
            "refund_amount_inr": 14990.0,
            "courier_inbound_weight_grams": 238.0,
            "status": "Pending Analyst Review",
            "assigned_analyst": "ananya.sharma@returnshield.in",
            "created_at": now - timedelta(days=1, hours=8),
            "updated_at": now - timedelta(days=1, hours=8),
            "is_synthetic": True,
        },
        # Low Risk Legitimate CLM-2068
        {
            "claim_id": "CLM-2068",
            "customer_id": "CUST-0412",
            "order_id": "ORD-8714",
            "product_sku": "SHOE-RUN9",
            "product_name": "Running Shoes (Size UK 9)",
            "return_reason_category": "Size / Fit Issue",
            "return_reason_text": "Size mismatch; requesting UK 10 exchange or refund.",
            "refund_amount_inr": 3499.0,
            "courier_inbound_weight_grams": 738.0,
            "status": "Approved Legitimate",
            "assigned_analyst": "ananya.sharma@returnshield.in",
            "created_at": now - timedelta(days=2),
            "updated_at": now - timedelta(days=2),
            "is_synthetic": True,
        },
        # Medium Risk CLM-2065
        {
            "claim_id": "CLM-2065",
            "customer_id": "CUST-1530",
            "order_id": "ORD-8692",
            "product_sku": "DOCK-USBC",
            "product_name": "USB-C Docking Station",
            "return_reason_category": "Compatibility Issue",
            "return_reason_text": "Incompatible with dual HDMI output on corporate laptop.",
            "refund_amount_inr": 6750.0,
            "courier_inbound_weight_grams": 338.0,
            "status": "Pending Analyst Review",
            "assigned_analyst": "rhea.kulkarni@returnshield.in",
            "created_at": now - timedelta(days=2, hours=10),
            "updated_at": now - timedelta(days=2, hours=10),
            "is_synthetic": True,
        },
        # Insufficient History Claim CLM-2093
        {
            "claim_id": "CLM-2093",
            "customer_id": "CUST-2410",
            "order_id": "ORD-9150",
            "product_sku": "EB-PRO2",
            "product_name": "Noise-Cancelling Earbuds Pro",
            "return_reason_category": "Defective / Not Working",
            "return_reason_text": "Left earbud audio crackling intermittently.",
            "refund_amount_inr": 5499.0,
            "courier_inbound_weight_grams": 179.0,
            "status": "Pending Analyst Review",
            "assigned_analyst": "ananya.sharma@returnshield.in",
            "created_at": now - timedelta(hours=3),
            "updated_at": now - timedelta(hours=3),
            "is_synthetic": True,
        },
    ]

    # Add extra historical claims across past 14 days for realistic dashboard time-series & cohort analytics
    for idx, cid in enumerate(["CUST-2301", "CUST-2305", "CUST-2311", "CUST-2318", "CUST-2219", "CUST-1892"]):
        c_orders = [o for o in orders if o["customer_id"] == cid]
        if c_orders:
            target_ord = c_orders[0]
            prod = next(p for p in products if p["sku"] == target_ord["sku"])
            claims_seed.append({
                "claim_id": f"CLM-205{idx}",
                "customer_id": cid,
                "order_id": target_ord["order_id"],
                "product_sku": prod["sku"],
                "product_name": prod["name"],
                "return_reason_category": "Empty Box Received" if cid == "CUST-2219" else "Defective / Not Working",
                "return_reason_text": "Customer reported defect upon initial setup.",
                "refund_amount_inr": target_ord["order_value_inr"],
                "courier_inbound_weight_grams": target_ord["outbound_weight_grams"] - (350 if cid == "CUST-2318" else 5),
                "status": "Pending Analyst Review",
                "assigned_analyst": "rhea.kulkarni@returnshield.in",
                "created_at": now - timedelta(days=idx + 3),
                "updated_at": now - timedelta(days=idx + 3),
                "is_synthetic": True,
            })

    for clm in claims_seed:
        if db["return_claims"].find_one({"claim_id": clm["claim_id"]}, {"_id": 1}) is None:
            db["return_claims"].insert_one(clm)

    # 9. Generate real image evidence files on disk and analyze via CV pipeline
    upload_dir = Path(settings.UPLOAD_DIR)
    evidence_specs = [
        ("EVD-2085-01", "CLM-2085", "WH-400BLK", "swap", "clm2085_headphone_return.png", True),
        ("EVD-2091-01", "CLM-2091", "CAM-4K88", "empty_box", "clm2091_empty_carton.png", True),
        ("EVD-2079-01", "CLM-2079", "KB-MECH01", "swap", "clm2079_keyboard_return.png", True),
        ("EVD-2068-01", "CLM-2068", "SHOE-RUN9", "match", "clm2068_shoes_return.png", False),
    ]
    for ev_id, clm_id, sku, variant, fname, mismatch_tag in evidence_specs:
        if db["evidence"].find_one({"evidence_id": ev_id}, {"_id": 1}) is not None:
            continue
        fpath = _create_synthetic_evidence_image(upload_dir / fname, f"{clm_id} {sku}", variant=variant)
        ref_path = catalog_dir / f"{sku}_ref.png"
        cv_analysis = analyze_image_evidence(fpath, reference_path=ref_path, enable_ocr=True)
        db["evidence"].insert_one({
            "evidence_id": ev_id,
            "claim_id": clm_id,
            "filename": fname,
            "content_type": "image/png",
            "storage_path": str(fpath),
            "sha256": cv_analysis["sha256"],
            "file_size_bytes": cv_analysis["file_size_bytes"],
            "simulated_mismatch_tag": mismatch_tag,
            "analysis": cv_analysis,
            "analyst_note": "Initial automated CV & perceptual hash scan completed.",
            "uploaded_by": "system-seed",
            "uploaded_at": now - timedelta(hours=5),
            "is_synthetic": True,
        })

    # 10. Execute full 7-agent orchestrator on active showcase claims (idempotent on partial DBs)
    for clm_doc in claims_seed:
        cid = clm_doc["claim_id"]
        if db["investigations"].find_one({"claim_id": cid}, {"_id": 1}) is not None:
            continue
        orig_status = clm_doc["status"]
        run_full_investigation(
            db,
            claim_id=cid,
            actor_id="USR-ANANYA-04",
            actor_email="ananya.sharma@returnshield.in",
            persist=True,
        )
        # Preserve closed / forwarded showcase states cleanly
        if orig_status in ("Approved Legitimate", "ACCEPTED"):
            db["return_claims"].update_one(
                {"claim_id": cid},
                {"$set": {"status": "ACCEPTED", "forwarded_to_supervisor": True, "supervisor_review_status": "accepted", "delivery_feedback_status": "submitted", "delivery_feedback_locked": True}},
            )
        elif orig_status in ("Confirmed Fraud", "REJECTED"):
            db["return_claims"].update_one(
                {"claim_id": cid},
                {"$set": {"status": "REJECTED", "forwarded_to_supervisor": True, "supervisor_review_status": "rejected", "delivery_feedback_status": "submitted", "delivery_feedback_locked": True}},
            )
        elif orig_status == "Escalated to Supervisor":
            db["return_claims"].update_one(
                {"claim_id": cid},
                {"$set": {"status": "AWAITING_DELIVERY_AGENT_FEEDBACK", "forwarded_to_supervisor": True, "investigation_status": "forwarded", "supervisor_review_status": "awaiting_feedback"}},
            )

    # 11. Seed historical supervisor decisions & operational delivery feedback
    if db["delivery_feedback"].count_documents({}) == 0:
        db["delivery_feedback"].insert_many([
            {
                "feedback_id": "DFB-2068-01",
                "claim_id": "CLM-2068",
                "delivery_agent_id": "USR-DLV-01",
                "delivery_agent_name": "Vikramjeet Verma",
                "inspection_status": "Item Condition Verified",
                "product_condition": "Intact / Unused",
                "packaging_condition": "Factory Sealed",
                "tampering_or_usage_flag": "None",
                "observations": "Shoe box factory seal intact; returned size UK 9 verified.",
                "evidence_ids": [],
                "remarks": "Clean doorstep return intake.",
                "is_active": True,
                "version": 1,
                "is_update": False,
                "submitted_at": now - timedelta(hours=4),
                "updated_at": now - timedelta(hours=4),
            },
            {
                "feedback_id": "DFB-1640-01",
                "claim_id": "CLM-1640",
                "delivery_agent_id": "USR-DLV-01",
                "delivery_agent_name": "Vikramjeet Verma",
                "inspection_status": "Mismatch / Missing Suspected",
                "product_condition": "Missing Parts / Empty",
                "packaging_condition": "Opened / Resealed",
                "tampering_or_usage_flag": "Tampered Seal",
                "observations": "Outer carton resealed with non-OEM tape; empty internal tray.",
                "evidence_ids": [],
                "remarks": "Flagged at Pune intake hub.",
                "is_active": True,
                "version": 1,
                "is_update": False,
                "submitted_at": now - timedelta(days=57),
                "updated_at": now - timedelta(days=57),
            },
        ])
    seed_decisions = [
        {
            "decision_id": "DEC-2068-01",
            "claim_id": "CLM-2068",
            "supervisor_id": "USR-VIKRAM-01",
            "supervisor_name": "Vikram Nair",
            "supervisor_email": "vikram.nair@returnshield.in",
            "analyst_id": "USR-VIKRAM-01",
            "analyst_name": "Vikram Nair (Supervisor)",
            "analyst_email": "vikram.nair@returnshield.in",
            "action": "ACCEPTED",
            "decision": "ACCEPTED",
            "notes": "Verified shoe size mismatch; clean visual match & intact delivery feedback.",
            "justification": "Verified shoe size mismatch; clean visual match & intact delivery feedback.",
            "ground_truth_label": "Legitimate Return",
            "decided_at": now - timedelta(hours=3),
            "is_synthetic": True,
        },
        {
            "decision_id": "DEC-1640-01",
            "claim_id": "CLM-1640",
            "supervisor_id": "USR-VIKRAM-01",
            "supervisor_name": "Vikram Nair",
            "supervisor_email": "vikram.nair@returnshield.in",
            "analyst_id": "USR-VIKRAM-01",
            "analyst_name": "Vikram Nair (Supervisor)",
            "analyst_email": "vikram.nair@returnshield.in",
            "action": "REJECTED",
            "decision": "REJECTED",
            "notes": "Warehouse & delivery inspection confirmed empty dummy chassis returned.",
            "justification": "Warehouse & delivery inspection confirmed empty dummy chassis returned.",
            "ground_truth_label": "Confirmed Fraud",
            "decided_at": now - timedelta(days=56),
            "is_synthetic": True,
        },
    ]
    if db["supervisor_decisions"].count_documents({}) == 0:
        db["supervisor_decisions"].insert_many([dict(d) for d in seed_decisions])
    if db["analyst_decisions"].count_documents({}) == 0:
        db["analyst_decisions"].insert_many([dict(d) for d in seed_decisions])
    migrate_legacy_workflow_data(db)

    record_audit_event(
        db,
        actor_id="USR-ADMIN-01",
        actor_email="admin@returnshield.in",
        event_type="SYSTEM_SEED_COMPLETED",
        record_ref="SEED-SYNTH-2026",
        details={"claims_seeded": len(claims_seed), "customers_seeded": len(customers)},
        is_synthetic=True,
    )

    return {
        "seeded": True,
        "users": len(users),
        "products": len(products),
        "customers": len(customers),
        "orders": len(orders),
        "claims": len(claims_seed),
    }


def ensure_initial_admin(db: Database) -> dict[str, Any]:
    """Create the single designated 'admin' user once from ADMIN_* environment variables."""
    settings = get_settings()
    admin_name = settings.ADMIN_NAME.strip()
    admin_email = settings.ADMIN_EMAIL.strip().lower()
    admin_password = settings.ADMIN_PASSWORD

    if not admin_name or not admin_email or not admin_password:
        return {"created": False, "reason": "ADMIN_* environment variables not configured"}

    existing_admin = db["users"].find_one({"role": "admin"}, {"password_hash": 0})
    if existing_admin is not None:
        return {
            "created": False,
            "reason": "Admin account already exists",
            "user_code": existing_admin.get("user_code"),
        }

    existing_email = db["users"].find_one({"email": admin_email}, {"password_hash": 0})
    if existing_email is not None:
        logger.warning(
            "Skipping initial admin creation: configured ADMIN_EMAIL (%s) already belongs to %s.",
            admin_email,
            existing_email.get("user_code"),
        )
        return {
            "created": False,
            "reason": "Configured ADMIN_EMAIL already belongs to an existing user",
            "user_code": existing_email.get("user_code"),
        }

    now = datetime.now(timezone.utc)
    user_code = "USR-ROOT-ADMIN"
    if db["users"].find_one({"user_code": user_code}, {"_id": 1}) is not None:
        user_code = f"USR-ADMIN-{uuid4().hex[:6].upper()}"

    doc = {
        "user_code": user_code,
        "full_name": admin_name,
        "email": admin_email,
        "password_hash": hash_password(admin_password),
        "role": "admin",
        "is_active": True,
        "access_status": "allowed",
        "token_version": 0,
        "last_login": None,
        "created_at": now,
    }
    try:
        db["users"].insert_one(doc)
    except DuplicateKeyError:
        return {"created": False, "reason": "Admin account already exists"}

    record_audit_event(
        db,
        actor_id=user_code,
        actor_email=admin_email,
        event_type="ADMIN_ACCOUNT_INITIALIZED",
        record_ref=user_code,
        details={"role": "admin"},
    )
    logger.info("Initialized designated admin user %s (%s).", user_code, admin_email)
    return {"created": True, "user_code": user_code, "email": admin_email, "role": "admin"}


def ensure_delivery_agents(db: Database) -> dict[str, Any]:
    """
    Create the initial Delivery Agent user once from DELIVERY_AGENT_* environment variables
    only when no Delivery Agent record exists. Never overwrites existing emails, passwords,
    verification flags, preferences, or claim assignments.
    """
    if db["users"].count_documents({"role": "Delivery Agent"}) > 0:
        return {"created": False, "reason": "Delivery Agent records already exist"}

    settings = get_settings()
    dlv_name = (settings.DELIVERY_AGENT_NAME or "Return Shield Delivery Agent").strip()
    dlv_email = (settings.DELIVERY_AGENT_EMAIL or "").strip().lower()
    dlv_password = settings.DELIVERY_AGENT_PASSWORD or ""

    if not dlv_email or not dlv_password or "@" not in dlv_email:
        return {"created": False, "reason": "DELIVERY_AGENT_* environment variables not configured"}

    existing_conflict = db["users"].find_one(
        {"$or": [{"user_code": "USR-DLV-01"}, {"email": dlv_email}]},
        {"_id": 1, "user_code": 1},
    )
    if existing_conflict is not None:
        return {
            "created": False,
            "reason": "Delivery Agent user_code or email already exists",
            "user_code": existing_conflict.get("user_code"),
        }

    now = datetime.now(timezone.utc)
    doc = {
        "user_code": "USR-DLV-01",
        "full_name": dlv_name,
        "email": dlv_email,
        "password_hash": hash_password(dlv_password),
        "role": "Delivery Agent",
        "is_active": True,
        "email_verified": True,
        "access_status": "allowed",
        "token_version": 0,
        "last_login": None,
        "created_at": now,
    }
    try:
        db["users"].insert_one(doc)
    except DuplicateKeyError:
        return {"created": False, "reason": "Delivery Agent record already exists"}

    record_audit_event(
        db,
        actor_id="USR-DLV-01",
        actor_email=dlv_email,
        event_type="DELIVERY_AGENT_INITIALIZED",
        record_ref="USR-DLV-01",
        details={"role": "Delivery Agent"},
    )
    return {"created": True, "user_codes": ["USR-DLV-01"]}
