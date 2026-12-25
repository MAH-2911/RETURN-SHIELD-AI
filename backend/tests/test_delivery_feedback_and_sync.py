from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
from PIL import Image
import pytest
from app.audit.logger import verify_audit_chain
from app.core.workflow import migrate_delivery_feedback_uniqueness
from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def _make_png_bytes(color=(190, 140, 110)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (240, 180), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _create_assigned_claim(client, hdr, reason="Sealed package return claim test.") -> dict:
    cust = client.post(
        "/api/v1/customers",
        headers=hdr,
        json={
            "full_name": "Feedback Guard Customer",
            "email": "fb.guard@example.in",
            "city": "Pune",
            "pin_code": "411038",
            "address_line": "44 Kothrud Road",
            "device_ids": ["DEV-FB-01"],
            "ip_addresses": ["103.55.12.77"],
            "is_synthetic": True,
        },
    )
    assert cust.status_code == 201
    cid = cust.json()["customer_id"]

    ord_resp = client.post(
        "/api/v1/orders",
        headers=hdr,
        json={
            "customer_id": cid,
            "sku": "WH-400BLK",
            "order_value_inr": 4999.0,
            "outbound_weight_grams": 520.0,
            "payment_method": "UPI",
            "shipping_city": "Pune",
            "shipping_pin": "411038",
            "is_synthetic": True,
        },
    )
    assert ord_resp.status_code == 201
    oid = ord_resp.json()["order_id"]

    clm = client.post(
        "/api/v1/claims",
        headers=hdr,
        json={
            "customer_id": cid,
            "order_id": oid,
            "return_reason_category": "Damaged in Transit",
            "return_reason_text": reason,
            "refund_amount_inr": 4999.0,
            "courier_inbound_weight_grams": 240.0,
            "is_synthetic": True,
        },
    )
    assert clm.status_code == 201
    return clm.json()


def test_duplicate_feedback_blocked_409_and_concurrent_race_safe(client, test_db):
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    dlv_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")

    clm = _create_assigned_claim(client, analyst_hdr)
    claim_id = clm["claim_id"]

    # 1. Verify unique partial indexes exist in MongoDB
    fb_indexes = test_db["delivery_feedback"].index_information()
    assert "unique_active_feedback_per_claim" in fb_indexes
    assert fb_indexes["unique_active_feedback_per_claim"]["unique"] is True

    email_indexes = test_db["email_deliveries"].index_information()
    assert "unique_active_email_idempotency" in email_indexes
    assert email_indexes["unique_active_email_idempotency"]["unique"] is True

    # 2. Direct API feedback WITHOUT inspection image is rejected (422 / 400)
    no_img = client.post(
        f"/api/v1/delivery/claims/{claim_id}/feedback",
        headers=dlv_hdr,
        json={
            "inspection_status": "Parcel Inspected",
            "product_condition": "Intact / Unused",
            "packaging_condition": "Factory Sealed",
            "tampering_or_usage_flag": "None",
            "observations": "Tried submitting without any photo.",
            "evidence_ids": [],
        },
    )
    assert no_img.status_code in (400, 422)

    # 3. Invalid / spoofed / empty image uploads are rejected cleanly with zero orphan files
    before_ev_count = test_db["evidence"].count_documents({"claim_id": claim_id})
    bad_spoof = client.post(
        f"/api/v1/delivery/claims/{claim_id}/evidence",
        headers=dlv_hdr,
        data={"note": "Spoofed PNG"},
        files={"file": ("evil.png", b"<html><script>alert(1)</script></html>", "image/png")},
    )
    assert bad_spoof.status_code == 400
    bad_empty = client.post(
        f"/api/v1/delivery/claims/{claim_id}/evidence",
        headers=dlv_hdr,
        data={"note": "Empty file"},
        files={"file": ("empty.png", b"", "image/png")},
    )
    assert bad_empty.status_code == 400
    assert test_db["evidence"].count_documents({"claim_id": claim_id}) == before_ev_count

    # 4. Upload valid image, remove staged photo cleanly, then upload final valid image
    staged = client.post(
        f"/api/v1/delivery/claims/{claim_id}/evidence",
        headers=dlv_hdr,
        data={"note": "Staged photo 1"},
        files={"file": ("staged_1.png", _make_png_bytes((200, 200, 200)), "image/png")},
    )
    assert staged.status_code == 201
    staged_id = staged.json()["evidence_id"]
    assert client.delete(f"/api/v1/delivery/claims/{claim_id}/evidence/{staged_id}", headers=dlv_hdr).status_code == 200
    assert test_db["evidence"].find_one({"evidence_id": staged_id}) is None

    valid_ev = client.post(
        f"/api/v1/delivery/claims/{claim_id}/evidence",
        headers=dlv_hdr,
        data={"note": "Final verified parcel photo"},
        files={"file": ("verified_parcel.png", _make_png_bytes((150, 190, 220)), "image/png")},
    )
    assert valid_ev.status_code == 201
    ev_id = valid_ev.json()["evidence_id"]

    # 5. Concurrent duplicate submissions: strictly ONE succeeds (201) and others get 409 Conflict
    payload = {
        "inspection_status": "Damaged Packaging Observed",
        "product_condition": "Physically Damaged",
        "packaging_condition": "Torn / Crushed",
        "tampering_or_usage_flag": "Damaged",
        "observations": "Outer carton corner crushed; inner box dented at doorstep.",
        "evidence_ids": [ev_id],
        "remarks": "Concurrent duplicate guard verification.",
    }
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(
            pool.map(
                lambda _: client.post(f"/api/v1/delivery/claims/{claim_id}/feedback", headers=dlv_hdr, json=payload),
                range(4),
            )
        )
    codes = sorted(r.status_code for r in responses)
    assert codes == [201, 409, 409, 409], f"Expected single 201 and three 409s, got {codes}"
    assert test_db["delivery_feedback"].count_documents({"claim_id": claim_id, "is_active": True}) == 1

    # 6. Repeated PUT / POST / multipart upload after lock all return 409 and leave NO orphaned files
    dup_put = client.put(f"/api/v1/delivery/claims/{claim_id}/feedback", headers=dlv_hdr, json=payload)
    assert dup_put.status_code == 409
    assert "Feedback already submitted" in dup_put.json()["detail"]

    ev_count_locked = test_db["evidence"].count_documents({"claim_id": claim_id})
    dup_multipart = client.post(
        f"/api/v1/delivery/claims/{claim_id}/feedback",
        headers=dlv_hdr,
        data={
            "inspection_status": "Parcel Inspected",
            "product_condition": "Intact / Unused",
            "packaging_condition": "Factory Sealed",
            "observations": "Multipart duplicate attempt should roll back.",
        },
        files={"file": ("dup_attempt.png", _make_png_bytes((100, 100, 100)), "image/png")},
    )
    assert dup_multipart.status_code == 409
    assert test_db["evidence"].count_documents({"claim_id": claim_id}) == ev_count_locked

    # 7. Order-independent status: feedback already submitted BEFORE Analyst runs & forwards -> READY_FOR_SUPERVISOR_REVIEW immediately
    assert client.post(f"/api/v1/investigations/run/{claim_id}", headers=analyst_hdr).status_code == 200
    fwd = client.post(f"/api/v1/claims/{claim_id}/forward-to-supervisor", headers=analyst_hdr, json={})
    assert fwd.status_code == 200
    assert fwd.json()["status"] == "READY_FOR_SUPERVISOR_REVIEW"

    # 8. Controlled Supervisor reopening preserves original v1 feedback & accepts single amended v2 with image
    reopen = client.post(
        f"/api/v1/supervisor/claims/{claim_id}/request-delivery-info",
        headers=sup_hdr,
        json={"reason": "Please attach side serial label angle photo and confirm seal."},
    )
    assert reopen.status_code == 200
    assert reopen.json()["status"] == "AWAITING_DELIVERY_AGENT_FEEDBACK"

    # Supervisor cannot accept/reject while reopened amendment is pending
    gate_blocked = client.post(
        f"/api/v1/supervisor/claims/{claim_id}/decision",
        headers=sup_hdr,
        json={"decision": "REJECTED", "justification": "Trying to bypass reopened gate."},
    )
    assert gate_blocked.status_code == 400
    assert "AWAITING DELIVERY AGENT FEEDBACK" in gate_blocked.json()["detail"]

    # Delivery Agent submits amended v2 via multipart atomically
    amended = client.post(
        f"/api/v1/delivery/claims/{claim_id}/feedback",
        headers=dlv_hdr,
        data={
            "inspection_status": "Follow-Up Info Provided",
            "product_condition": "Physically Damaged",
            "packaging_condition": "Torn / Crushed",
            "tampering_or_usage_flag": "Damaged",
            "observations": "Uploaded side serial label photo confirming SKU match with dented shell.",
        },
        files={"file": ("serial_angle.png", _make_png_bytes((220, 170, 90)), "image/png")},
    )
    assert amended.status_code == 201, amended.text
    assert amended.json()["claim"]["status"] == "READY_FOR_SUPERVISOR_REVIEW"
    assert test_db["delivery_feedback"].count_documents({"claim_id": claim_id}) == 2
    assert test_db["delivery_feedback"].count_documents({"claim_id": claim_id, "is_active": True}) == 1
    v1_doc = test_db["delivery_feedback"].find_one({"claim_id": claim_id, "version": 1})
    v2_doc = test_db["delivery_feedback"].find_one({"claim_id": claim_id, "version": 2})
    assert v1_doc["is_active"] is False
    assert v1_doc["superseded_by"] == v2_doc["feedback_id"]
    assert v2_doc["is_active"] is True
    assert "serial label" in v2_doc["reopened_reason"].lower()

    # Re-locked again after amendment
    assert client.post(f"/api/v1/delivery/claims/{claim_id}/feedback", headers=dlv_hdr, json=payload).status_code == 409

    # Final Supervisor decision works cleanly
    sup_accept = client.post(
        f"/api/v1/supervisor/claims/{claim_id}/decision",
        headers=sup_hdr,
        json={"decision": "ACCEPTED", "justification": "Transit damage confirmed with both v1 and v2 photos."},
    )
    assert sup_accept.status_code == 201
    assert test_db["return_claims"].find_one({"claim_id": claim_id})["status"] == "ACCEPTED"
    assert verify_audit_chain(test_db)["verified"] is True


def test_safe_legacy_duplicate_feedback_migration(test_db):
    now = datetime.now(timezone.utc)
    cid = "CLM-MIG-991"
    test_db["return_claims"].insert_one({
        "claim_id": cid,
        "customer_id": "CUST-1048",
        "order_id": "ORD-9041",
        "status": "AWAITING_DELIVERY_AGENT_FEEDBACK",
        "assigned_delivery_agent_id": "USR-DLV-01",
        "created_at": now - timedelta(hours=3),
        "updated_at": now - timedelta(hours=3),
    })
    test_db["delivery_feedback"].insert_many([
        {
            "feedback_id": "DFB-MIG-OLD",
            "claim_id": cid,
            "delivery_agent_id": "USR-DLV-01",
            "delivery_agent_name": "Vikramjeet Verma",
            "inspection_status": "Parcel Inspected",
            "product_condition": "Intact / Unused",
            "packaging_condition": "Factory Sealed",
            "observations": "Old duplicate entry 1",
            "evidence_ids": [],
            "submitted_at": now - timedelta(hours=2),
        },
        {
            "feedback_id": "DFB-MIG-NEW",
            "claim_id": cid,
            "delivery_agent_id": "USR-DLV-01",
            "delivery_agent_name": "Vikramjeet Verma",
            "inspection_status": "Parcel Inspected",
            "product_condition": "Intact / Unused",
            "packaging_condition": "Factory Sealed",
            "observations": "Newest canonical entry 2",
            "evidence_ids": [],
            "submitted_at": now - timedelta(hours=1),
        },
    ])

    summary = migrate_delivery_feedback_uniqueness(test_db)
    assert summary["claims_deduplicated"] >= 1
    assert test_db["delivery_feedback"].count_documents({"claim_id": cid}) == 2
    assert test_db["delivery_feedback"].count_documents({"claim_id": cid, "is_active": True}) == 1
    canon = test_db["delivery_feedback"].find_one({"claim_id": cid, "is_active": True})
    old = test_db["delivery_feedback"].find_one({"feedback_id": "DFB-MIG-OLD"})
    assert canon["feedback_id"] == "DFB-MIG-NEW"
    assert old["is_active"] is False
    assert old["superseded_by"] == "DFB-MIG-NEW"


def test_sse_stream_authentication(client):
    assert client.get("/api/v1/events/stream?token=invalid-token").status_code == 401
    login = client.post("/api/v1/auth/login", json={"email": "ananya.sharma@returnshield.in", "password": "Analyst@1234"})
    assert login.status_code == 200
    tok = login.json()["access_token"]
    resp = client.get(f"/api/v1/events/stream?token={tok}&once=true")
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers.get("content-type", "")
    assert "event: connected" in resp.text

    dlv_login = client.post("/api/v1/auth/login", json={"email": TEST_DELIVERY_EMAIL, "password": TEST_DELIVERY_PASSWORD})
    assert dlv_login.status_code == 200
    dlv_resp = client.get(f"/api/v1/events/stream?token={dlv_login.json()['access_token']}&once=true")
    assert dlv_resp.status_code == 200
    assert "event: connected" in dlv_resp.text
