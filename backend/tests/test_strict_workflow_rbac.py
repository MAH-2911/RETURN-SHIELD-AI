from concurrent.futures import ThreadPoolExecutor
import io
from PIL import Image
from app.audit.logger import verify_audit_chain
from app.core.workflow import assign_delivery_agent_atomically
from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def _create_claim_via_api(client, hdr, reason="Empty box at pickup doorstep.") -> dict:
    cust_resp = client.post(
        "/api/v1/customers",
        headers=hdr,
        json={
            "full_name": "Workflow Subject",
            "email": "workflow.subject@example.in",
            "city": "Pune",
            "pin_code": "411038",
            "address_line": "10 Baner Road, Pune",
            "device_ids": ["DEV-WF-01"],
            "ip_addresses": ["103.55.12.90"],
            "is_synthetic": True,
        },
    )
    assert cust_resp.status_code == 201
    cid = cust_resp.json()["customer_id"]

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

    clm_resp = client.post(
        "/api/v1/claims",
        headers=hdr,
        json={
            "customer_id": cid,
            "order_id": oid,
            "return_reason_category": "Empty Box Received",
            "return_reason_text": reason,
            "refund_amount_inr": 4999.0,
            "courier_inbound_weight_grams": 195.0,
            "is_synthetic": True,
        },
    )
    assert clm_resp.status_code == 201, clm_resp.text
    return clm_resp.json()


def test_auto_assignment_concurrency_and_no_eligible_agent(client, test_db):
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")

    # 1. With USR-DLV-01 verified & USR-DLV-02 unverified, auto-assignment ONLY ever picks eligible USR-DLV-01
    clm = _create_claim_via_api(client, analyst_hdr)
    claim_id = clm["claim_id"]
    assert clm["assigned_delivery_agent_id"] == "USR-DLV-01"
    assert clm["assignment_status"] == "assigned"
    assert clm["assignment_method"] == "automatic_random"
    assert clm["status"] == "DELIVERY_AGENT_ASSIGNED"
    assert test_db["assignment_history"].count_documents({"claim_id": claim_id}) == 1

    # Editing claim preserves assignment (no random reassignment on edit) & rejects tampered fields (422)
    patch_ok = client.patch(
        f"/api/v1/claims/{claim_id}",
        headers=analyst_hdr,
        json={"courier_inbound_weight_grams": 205.0},
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["assigned_delivery_agent_id"] == "USR-DLV-01"

    tamper = client.patch(
        f"/api/v1/claims/{claim_id}",
        headers=analyst_hdr,
        json={"status": "ACCEPTED", "assigned_delivery_agent_id": "USR-DLV-02"},
    )
    assert tamper.status_code == 422

    # Admin manual override blocked while USR-DLV-01 remains eligible (409)
    assert (
        client.post(
            f"/api/v1/claims/{claim_id}/assign-delivery-agent",
            headers=admin_hdr,
            json={"reason": "Attempt override of healthy agent"},
        ).status_code
        == 409
    )

    # 2. No eligible Delivery Agent scenario -> claim marked delivery_assignment_pending + warning + audit failure
    test_db["users"].update_many({"role": "Delivery Agent"}, {"$set": {"is_active": False}})
    try:
        unassigned = _create_claim_via_api(client, analyst_hdr, reason="No active agents available test.")
        pending_id = unassigned["claim_id"]
        assert unassigned["assigned_delivery_agent_id"] is None
        assert unassigned["assignment_status"] == "delivery_assignment_pending"
        assert unassigned["status"] == "NEW"
        assert "delivery_assignment_pending" in (unassigned.get("assignment_warning") or "")
        assert test_db["audit_logs"].find_one({"record_ref": pending_id, "event_type": "DELIVERY_AGENT_ASSIGNMENT_FAILED"})
    finally:
        test_db["users"].update_one({"user_code": "USR-DLV-01"}, {"$set": {"is_active": True}})
        test_db["users"].update_one({"user_code": "USR-DLV-02"}, {"$set": {"is_active": True}})

    # 3. Concurrent atomic assignment race safety: only ONE thread succeeds on pending_id
    dlv_doc = test_db["users"].find_one({"user_code": "USR-DLV-01"})
    actor = {"user_code": "USR-ADMIN-01", "email": "admin@returnshield.in"}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(
                lambda i: assign_delivery_agent_atomically(
                    test_db,
                    claim_id=pending_id,
                    agent_doc=dlv_doc,
                    actor=actor,
                    method="admin_pending_assignment",
                    reason=f"Concurrent assignment worker {i}",
                    require_unassigned=True,
                ),
                range(4),
            )
        )
    successes = [r for r in results if r is not None]
    assert len(successes) == 1
    assert test_db["return_claims"].find_one({"claim_id": pending_id})["assigned_delivery_agent_id"] == "USR-DLV-01"


def test_strict_rbac_isolation_gates_and_supervisor_approval_workflow(client, test_db):
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    dlv1_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)

    # Ensure a second verified delivery agent exists for cross-agent isolation test
    dlv2_email = "delivery.mumbai02@returnshield.in"
    dlv2_resp = client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "full_name": "Rohan Courier Mumbai",
            "email": dlv2_email,
            "password": TEST_DELIVERY_PASSWORD,
            "role": "Delivery Agent",
            "is_active": True,
            "email_verified": False,  # keep unverified so auto-assign deterministically picks USR-DLV-01
        },
    )
    assert dlv2_resp.status_code == 201
    dlv2_hdr = auth_headers(client, dlv2_email, TEST_DELIVERY_PASSWORD)

    clm = _create_claim_via_api(client, analyst_hdr, reason="Strict workflow RBAC and feedback gate test.")
    claim_id = clm["claim_id"]
    assert clm["assigned_delivery_agent_id"] == "USR-DLV-01"

    # Analyst cannot forward before completing investigation
    assert client.post(f"/api/v1/claims/{claim_id}/forward-to-supervisor", headers=analyst_hdr, json={}).status_code == 400

    # Delivery Agent isolation & strict blocking from internal routes
    assert client.get(f"/api/v1/delivery/claims/{claim_id}", headers=dlv2_hdr).status_code == 403
    assert client.post(f"/api/v1/delivery/claims/{claim_id}/feedback", headers=dlv2_hdr, json={
        "inspection_status": "Parcel Inspected",
        "product_condition": "Intact / Unused",
        "packaging_condition": "Factory Sealed",
        "observations": "Unauthorized agent attempt.",
    }).status_code == 403
    assert client.get("/api/v1/claims", headers=dlv1_hdr).status_code == 403
    assert client.get(f"/api/v1/claims/{claim_id}", headers=dlv1_hdr).status_code == 403
    assert client.post(f"/api/v1/investigations/run/{claim_id}", headers=dlv1_hdr).status_code == 403
    assert client.get(f"/api/v1/reports/{claim_id}", headers=dlv1_hdr).status_code == 403
    assert client.get("/api/v1/analytics/dashboard", headers=dlv1_hdr).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=dlv1_hdr).status_code == 403

    # Delivery Agent sees ONLY assigned claim with sanitized operational payload (no scores/AI)
    dlv_list = client.get("/api/v1/delivery/claims", headers=dlv1_hdr)
    assert dlv_list.status_code == 200
    assert any(item["claim_id"] == claim_id for item in dlv_list.json()["items"])
    dlv_detail = client.get(f"/api/v1/delivery/claims/{claim_id}", headers=dlv1_hdr).json()
    assert "risk_score" not in dlv_detail["claim"]
    assert "investigation_notes" not in dlv_detail["claim"]

    # Analyst completes 7 agents & cannot finalize/decide claim
    inv_run = client.post(f"/api/v1/investigations/run/{claim_id}", headers=analyst_hdr)
    assert inv_run.status_code == 200
    assert inv_run.json()["investigation"]["status"] == "completed"

    # Analyst blocked from decisions, supervisor endpoints, resend email, and manual assignment
    assert client.post("/api/v1/decisions", headers=analyst_hdr, json={"claim_id": claim_id, "decision": "Mark as Legitimate Return", "notes": "Forbidden"}).status_code == 403
    assert client.post(f"/api/v1/supervisor/claims/{claim_id}/decision", headers=analyst_hdr, json={"decision": "ACCEPTED", "justification": "Forbidden"}).status_code == 403
    assert client.post(f"/api/v1/reports/{claim_id}/resend-email", headers=analyst_hdr).status_code == 403
    assert client.post(f"/api/v1/claims/{claim_id}/assign-delivery-agent", headers=analyst_hdr, json={"reason": "Forbidden"}).status_code == 403

    # Even Admin CANNOT finalize Supervisor decision (Supervisor-only enforcement)
    assert client.post(f"/api/v1/supervisor/claims/{claim_id}/decision", headers=admin_hdr, json={"decision": "ACCEPTED", "justification": "Admin bypass attempt"}).status_code == 403

    # Supervisor cannot finalize BEFORE Analyst forwards
    before_fwd = client.post(
        f"/api/v1/supervisor/claims/{claim_id}/decision",
        headers=sup_hdr,
        json={"decision": "ACCEPTED", "justification": "Too early before forwarding"},
    )
    assert before_fwd.status_code == 400

    # Analyst forwards investigation -> enters AWAITING_DELIVERY_AGENT_FEEDBACK
    fwd = client.post(
        f"/api/v1/claims/{claim_id}/forward-to-supervisor",
        headers=analyst_hdr,
        json={"notes": "Ready for Supervisor after delivery inspection."},
    )
    assert fwd.status_code == 200
    assert fwd.json()["status"] == "AWAITING_DELIVERY_AGENT_FEEDBACK"

    # Supervisor cannot finalize BEFORE Delivery Agent submits feedback
    before_fb = client.post(
        f"/api/v1/supervisor/claims/{claim_id}/decision",
        headers=sup_hdr,
        json={"decision": "ACCEPTED", "justification": "Too early before delivery feedback"},
    )
    assert before_fb.status_code == 400
    assert "AWAITING DELIVERY AGENT FEEDBACK" in before_fb.json()["detail"]

    # Delivery Agent uploads mandatory inspection image & submits feedback -> transitions to READY_FOR_SUPERVISOR_REVIEW
    dlv_buf = io.BytesIO()
    Image.new("RGB", (200, 160), color=(210, 210, 210)).save(dlv_buf, format="PNG")
    dlv_buf.seek(0)
    dlv_ev = client.post(
        f"/api/v1/delivery/claims/{claim_id}/evidence",
        headers=dlv1_hdr,
        data={"note": "Verified sealed box photo"},
        files={"file": ("sealed_box.png", dlv_buf.read(), "image/png")},
    )
    assert dlv_ev.status_code == 201, dlv_ev.text
    dlv_ev_id = dlv_ev.json()["evidence_id"]

    fb = client.post(
        f"/api/v1/delivery/claims/{claim_id}/feedback",
        headers=dlv1_hdr,
        json={
            "inspection_status": "Item Condition Verified",
            "product_condition": "Intact / Unused",
            "packaging_condition": "Factory Sealed",
            "tampering_or_usage_flag": "None",
            "observations": "Verified unopened retail box and 520g weight at doorstep.",
            "evidence_ids": [dlv_ev_id],
        },
    )
    assert fb.status_code == 201
    assert fb.json()["claim"]["status"] == "READY_FOR_SUPERVISOR_REVIEW"

    # Supervisor requests further investigation without losing previous investigation records
    req_inv = client.post(
        f"/api/v1/supervisor/claims/{claim_id}/request-investigation",
        headers=sup_hdr,
        json={"reason": "Verify serial barcode match via second scan before approving refund."},
    )
    assert req_inv.status_code == 200
    assert req_inv.json()["status"] == "ADDITIONAL_INVESTIGATION_REQUIRED"
    assert test_db["investigations"].count_documents({"claim_id": claim_id}) == 1

    # Analyst re-runs investigation & re-forwards; feedback remains preserved -> READY_FOR_SUPERVISOR_REVIEW
    assert client.post(f"/api/v1/investigations/run/{claim_id}", headers=analyst_hdr).status_code == 200
    assert test_db["investigations"].count_documents({"claim_id": claim_id}) == 2
    fwd2 = client.post(f"/api/v1/claims/{claim_id}/forward-to-supervisor", headers=analyst_hdr, json={})
    assert fwd2.status_code == 200
    assert fwd2.json()["status"] == "READY_FOR_SUPERVISOR_REVIEW"

    # Supervisor finalizes ACCEPTED decision
    accept = client.post(
        f"/api/v1/supervisor/claims/{claim_id}/decision",
        headers=sup_hdr,
        json={"decision": "ACCEPTED", "justification": "Both second investigation & sealed feedback confirm legitimate return."},
    )
    assert accept.status_code == 201
    assert accept.json()["decision"] == "ACCEPTED"

    # Invalid state transition after terminal ACCEPTED is blocked (400)
    assert (
        client.post(
            f"/api/v1/supervisor/claims/{claim_id}/decision",
            headers=sup_hdr,
            json={"decision": "REJECTED", "justification": "Invalid double decision"},
        ).status_code
        == 400
    )
    assert client.post(f"/api/v1/investigations/run/{claim_id}", headers=analyst_hdr).status_code == 400
    assert verify_audit_chain(test_db)["verified"] is True
