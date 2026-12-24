import io
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from app.cv.evidence import (
    analyze_image_evidence,
    get_tesseract_version,
    is_tesseract_available,
    resolve_tesseract_cmd,
)
from tests.conftest import auth_headers


def _make_text_image(
    lines: list[str],
    size: tuple[int, int] = (900, 420),
    rotate_deg: int = 0,
    blur_radius: float = 0.0,
) -> Image.Image:
    img = Image.new("RGB", size, color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 30)
    except Exception:
        font = ImageFont.load_default()
    y = 40
    for line in lines:
        draw.text((40, y), line, fill=(15, 15, 15), font=font)
        y += 56
    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    if rotate_deg:
        img = img.rotate(rotate_deg, expand=True, fillcolor=(255, 255, 255))
    return img


def test_tesseract_binary_configured_and_version():
    cmd = resolve_tesseract_cmd()
    assert cmd is not None
    assert is_tesseract_available() is True
    ver = get_tesseract_version()
    assert ver is not None and ver.startswith("5.")


def test_ocr_receipt_invoice_and_shipping_label_and_product(tmp_path: Path):
    # 1. Receipt / Invoice
    inv_path = tmp_path / "invoice.png"
    _make_text_image([
        "TAX INVOICE",
        "ORDER ID: ORD-9041",
        "ITEM: WH-400BLK HEADPHONES",
        "TOTAL PAID: INR 4,999",
    ]).save(inv_path)
    inv_res = analyze_image_evidence(inv_path, enable_ocr=True)
    assert inv_res["ocr_available"] is True
    assert inv_res["ocr_status"] in ("tesseract_executed", "tesseract_executed_low_confidence")
    assert inv_res["ocr_metadata"]["detected_document_type"] == "receipt_invoice"
    assert "ORD-9041" in inv_res["ocr_metadata"]["detected_order_ids"]
    assert 4999.0 in inv_res["ocr_metadata"]["detected_amounts_inr"]

    # 2. Shipping Label
    ship_path = tmp_path / "shipping_label.png"
    _make_text_image([
        "COURIER DISPATCH LABEL",
        "AWB: AWB9912045",
        "SHIP TO: PUNE PIN 411038",
        "WEIGHT: 380 g",
    ]).save(ship_path)
    ship_res = analyze_image_evidence(ship_path, enable_ocr=True)
    assert ship_res["ocr_metadata"]["detected_document_type"] == "shipping_label"
    assert 380.0 in ship_res["ocr_metadata"]["detected_weights_grams"]
    assert "AWB9912045" in ship_res["ocr_metadata"]["detected_serials"]

    # 3. Product Evidence
    prod_path = tmp_path / "product_plate.png"
    _make_text_image([
        "MODEL: WH-400BLK",
        "SERIAL: SN884120",
        "OEM AUDIO CORP",
    ]).save(prod_path)
    prod_res = analyze_image_evidence(prod_path, enable_ocr=True)
    assert prod_res["ocr_metadata"]["detected_document_type"] == "product_evidence"
    assert "WH-400BLK" in prod_res["ocr_metadata"]["detected_skus"]


def test_ocr_handles_rotated_blurry_and_unreadable_gracefully(tmp_path: Path):
    # Rotated 90 deg + slight blur
    rot_path = tmp_path / "rotated_receipt.png"
    _make_text_image(
        ["TAX INVOICE", "ORDER ID: ORD-9041", "TOTAL: INR 4999"],
        rotate_deg=90,
        blur_radius=1.1,
    ).save(rot_path)
    rot_res = analyze_image_evidence(rot_path, enable_ocr=True)
    assert rot_res["ocr_available"] is True
    assert rot_res["ocr_metadata"]["ocr_rotation_corrected_deg"] in (90, 270, 0)
    assert "ORD-9041" in rot_res["ocr_text"].upper() or rot_res["ocr_metadata"]["ocr_word_count"] >= 2

    # Completely blank / unreadable image must not raise
    blank_path = tmp_path / "blank.png"
    Image.new("RGB", (300, 200), color=(240, 240, 240)).save(blank_path)
    blank_res = analyze_image_evidence(blank_path, enable_ocr=True)
    assert blank_res["ocr_status"] == "tesseract_executed_no_text"
    assert blank_res["ocr_metadata"]["ocr_quality"] == "unreadable_or_no_text"

    # Non-cardinal tilted/skewed receipt (30 degrees) should recover readable tokens
    skew_path = tmp_path / "skewed_30.png"
    _make_text_image(
        ["TAX INVOICE", "ORDER ID: ORD-7788", "TOTAL: INR 6500"],
        rotate_deg=30,
    ).save(skew_path)
    skew_res = analyze_image_evidence(skew_path, enable_ocr=True)
    assert skew_res["ocr_available"] is True
    assert skew_res["ocr_metadata"]["ocr_word_count"] >= 2
    assert (
        "non_cardinal_deskew" in skew_res["ocr_metadata"]["ocr_preprocessing_applied"]
        or "ORD" in skew_res["ocr_text"].upper()
    )


def test_upload_to_investigation_workflow_with_real_ocr(client, test_db):
    hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")

    # Create fresh synthetic claim to verify full OCR -> MongoDB -> AG-01/AG-03/AG-05/AG-07 pipeline
    clm_resp = client.post(
        "/api/v1/claims",
        headers=hdr,
        json={
            "customer_id": "CUST-1048",
            "order_id": "ORD-9041",
            "return_reason_category": "Wrong Item / Counterfeit",
            "return_reason_text": "Uploading invoice mismatch for OCR test verification.",
            "refund_amount_inr": 4999.0,
            "is_synthetic": True,
        },
    )
    assert clm_resp.status_code == 201, clm_resp.text
    claim_id = clm_resp.json()["claim_id"]

    # Upload invoice containing conflicting order ID & INR amount
    buf = io.BytesIO()
    _make_text_image([
        "TAX INVOICE",
        "ORDER ID: ORD-1111",
        "TOTAL PAID: INR 19,500",
    ]).save(buf, format="PNG")
    buf.seek(0)

    up = client.post(
        "/api/v1/evidence/upload",
        headers=hdr,
        data={
            "claim_id": claim_id,
            "evidence_category": "receipt_invoice",
            "analyst_note": "OCR invoice verification upload",
        },
        files={"file": ("mismatch_invoice.png", buf.read(), "image/png")},
    )
    assert up.status_code == 201, up.text
    ev_doc = up.json()
    assert ev_doc["analysis"]["ocr_available"] is True
    assert ev_doc["analysis"]["ocr_metadata"]["detected_document_type"] == "receipt_invoice"
    assert "ORD-1111" in ev_doc["analysis"]["ocr_metadata"]["detected_order_ids"]

    # Verify persisted in MongoDB evidence collection
    stored = test_db["evidence"].find_one({"evidence_id": ev_doc["evidence_id"]})
    assert stored is not None
    assert stored["analysis"]["ocr_metadata"]["ocr_word_count"] >= 4

    # Run 7-agent investigation and verify AG-01 + AG-03 flagged the OCR discrepancy
    inv = client.post(f"/api/v1/investigations/run/{claim_id}", headers=hdr)
    assert inv.status_code == 200, inv.text
    execs = {e["agent_code"]: e for e in inv.json()["agent_executions"]}
    assert execs["AG-03"]["outputs"]["ocr_status"] in ("tesseract_executed", "tesseract_executed_low_confidence")
    ag03_descs = " ".join(f["description"] for f in execs["AG-03"]["findings"])
    assert "ORD-1111" in ag03_descs or "INR" in ag03_descs
    ag01_ids = {f["finding_id"] for f in execs["AG-01"]["findings"]}
    assert "FND-CA-OCR" in ag01_ids


def test_ocr_cardinal_and_upright_orientations_regression(tmp_path: Path):
    lines = ["TAX INVOICE", "ORDER ID: ORD-8842", "TOTAL: INR 7500"]

    # Upright (0 deg) should preserve 0 correction
    up_path = tmp_path / "upright.png"
    _make_text_image(lines, rotate_deg=0).save(up_path)
    up_res = analyze_image_evidence(up_path, enable_ocr=True)
    assert up_res["ocr_metadata"]["ocr_rotation_corrected_deg"] == 0
    assert "ORD-8842" in up_res["ocr_text"].upper()

    # 90, 180, 270 deg Pillow CCW rotations correspond to 90 CW, 180, 270 CW OpenCV corrections
    for deg in (90, 180, 270):
        rot_path = tmp_path / f"rot_{deg}.png"
        _make_text_image(lines, rotate_deg=deg, blur_radius=0.8).save(rot_path)
        res = analyze_image_evidence(rot_path, enable_ocr=True)
        assert res["ocr_available"] is True
        assert res["ocr_metadata"]["ocr_rotation_corrected_deg"] == deg
        assert "ORD-8842" in res["ocr_text"].upper() or res["ocr_metadata"]["ocr_word_count"] >= 4
