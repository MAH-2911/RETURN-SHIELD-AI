import io
from PIL import Image
from tests.conftest import auth_headers


def test_claims_search_filter_and_pagination(client):
    hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    resp = client.get("/api/v1/claims?search=CLM-2085", headers=hdr)
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert any(c["claim_id"] == "CLM-2085" for c in body["items"])

    filtered = client.get("/api/v1/claims?risk_category=Low&page_size=5", headers=hdr)
    assert filtered.status_code == 200
    for item in filtered.json()["items"]:
        assert item["risk_category"] == "Low"


def test_evidence_upload_valid_and_invalid(client):
    hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")

    # Reject non-image file
    bad = client.post(
        "/api/v1/evidence/upload",
        headers=hdr,
        data={"claim_id": "CLM-2085", "analyst_note": "Bad file"},
        files={"file": ("malware.txt", b"not-an-image", "text/plain")},
    )
    assert bad.status_code == 400

    # Accept valid PNG without EXIF (must not increase risk)
    buf = io.BytesIO()
    Image.new("RGB", (200, 200), color=(49, 95, 145)).save(buf, format="PNG")
    buf.seek(0)
    ok = client.post(
        "/api/v1/evidence/upload",
        headers=hdr,
        data={"claim_id": "CLM-2085", "analyst_note": "Unit test upload"},
        files={"file": ("test_evidence.png", buf.read(), "image/png")},
    )
    assert ok.status_code == 201
    ev = ok.json()
    assert ev["analysis"]["exif_present"] is False
    assert "0 risk penalty" in ev["analysis"]["exif_policy_note"]
    assert ev["analysis"]["phash"]

    # Re-uploading identical image on a different claim triggers cross-claim duplicate detection
    buf.seek(0)
    dup = client.post(
        "/api/v1/evidence/upload",
        headers=hdr,
        data={"claim_id": "CLM-2074", "analyst_note": "Duplicate image test"},
        files={"file": ("dup_evidence.png", buf.read(), "image/png")},
    )
    assert dup.status_code == 201
    matches = dup.json().get("duplicate_matches", [])
    assert any(m["claim_id"] == "CLM-2085" and m["match_type"] == "exact_sha256" for m in matches)
