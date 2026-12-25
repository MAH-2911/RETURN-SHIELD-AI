import io
from PIL import Image
from tests.conftest import TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD, auth_headers


def test_mandatory_end_to_end_workflow(client, test_db):
    """
    Executes all 17 steps of Section 13 Mandatory End-to-End Test:
    1. Admin logs in
    2. Admin creates customer
    3. Customer has an order
    4. Return claim submitted
    5. Evidence uploaded
    6. Investigation initiated
    7. All 7 agents execute
    8. Outputs aggregated
    9. Risk score calculated
    10. Risk classification displayed
    11. Explanation generated
    12. Fraud network relationships retrieved
    13. Analyst reviews findings
    14. Analyst records decision
    15. Decision saved in MongoDB
    16. Audit logs generated
    17. Investigation report (JSON + PDF) generated
    """
    # 1. Admin logs in
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")

    # 2. Admin creates a customer (with shared device DEV-44109 to test graph relationships!)
    cust_resp = client.post(
        "/api/v1/customers",
        headers=admin_hdr,
        json={
            "full_name": "E2E Verification Customer",
            "email": "e2e.customer@example.in",
            "city": "Pune",
            "pin_code": "411038",
            "address_line": "101 FC Road, Shivajinagar",
            "device_ids": ["DEV-44109"],
            "ip_addresses": ["103.42.88.19"],
            "is_synthetic": True,
        },
    )
    assert cust_resp.status_code == 201, cust_resp.text
    customer_id = cust_resp.json()["customer_id"]

    # 3. Customer has an order
    ord_resp = client.post(
        "/api/v1/orders",
        headers=admin_hdr,
        json={
            "customer_id": customer_id,
            "sku": "CAM-4K88",
            "order_value_inr": 64500.0,
            "outbound_weight_grams": 1180.0,
            "payment_method": "UPI",
            "is_synthetic": True,
        },
    )
    assert ord_resp.status_code == 201, ord_resp.text
    order_id = ord_resp.json()["order_id"]

    # 4. Return claim submitted by Analyst -> eligible Delivery Agent automatically assigned
    analyst_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")
    clm_resp = client.post(
        "/api/v1/claims",
        headers=analyst_hdr,
        json={
            "customer_id": customer_id,
            "order_id": order_id,
            "return_reason_category": "Empty Box Received",
            "return_reason_text": "Outer box arrived without camera body inside.",
            "refund_amount_inr": 64500.0,
            "courier_inbound_weight_grams": 210.0,
            "is_synthetic": True,
        },
    )
    assert clm_resp.status_code == 201, clm_resp.text
    claim_body = clm_resp.json()
    claim_id = claim_body["claim_id"]
    assert claim_body["assigned_delivery_agent_id"] == "USR-DLV-01"
    assert claim_body["status"] == "DELIVERY_AGENT_ASSIGNED"

    # 5. Evidence uploaded
    buf = io.BytesIO()
    Image.new("RGB", (320, 240), color=(220, 180, 180)).save(buf, format="PNG")
    buf.seek(0)
    ev_resp = client.post(
        "/api/v1/evidence/upload",
        headers=admin_hdr,
        data={"claim_id": claim_id, "analyst_note": "E2E uploaded carton image"},
        files={"file": ("e2e_carton.png", buf.read(), "image/png")},
    )
    assert ev_resp.status_code == 201, ev_resp.text

    # 6-11. Investigation initiated -> all 7 agents execute -> aggregated -> risk & explanation generated
    inv_resp = client.post(f"/api/v1/investigations/run/{claim_id}", headers=analyst_hdr)
    assert inv_resp.status_code == 200, inv_resp.text
    inv_body = inv_resp.json()
    executions = inv_body["agent_executions"]
    assert len(executions) == 7
    agent_codes = {e["agent_code"] for e in executions}
    assert agent_codes == {"AG-01", "AG-02", "AG-03", "AG-04", "AG-05", "AG-06", "AG-07"}

    assessment = inv_body["risk_assessment"]
    assert assessment["composite_score"] >= 0
    assert assessment["risk_category"] in ("Low", "Medium", "High", "Critical")
    assert len(inv_body["investigation"]["summary"]) > 20

    # 12. Fraud network relationships displayed when available
    graph_resp = client.get(f"/api/v1/graph?customer_id={customer_id}", headers=analyst_hdr)
    assert graph_resp.status_code == 200
    assert graph_resp.json()["node_count"] >= 3
    assert any(n["data"]["id"] == "DEV-44109" for n in graph_resp.json()["nodes"])

    # 13. Analyst adds note & forwards completed investigation to Supervisor (cannot make final decision)
    detail_resp = client.get(f"/api/v1/claims/{claim_id}", headers=analyst_hdr)
    assert detail_resp.status_code == 200
    assert len(detail_resp.json()["agent_executions"]) == 7

    fwd_resp = client.post(
        f"/api/v1/claims/{claim_id}/forward-to-supervisor",
        headers=analyst_hdr,
        json={"notes": "E2E verified empty-box weight variance and shared device DEV-44109."},
    )
    assert fwd_resp.status_code == 200
    assert fwd_resp.json()["status"] == "AWAITING_DELIVERY_AGENT_FEEDBACK"

    # 14. Delivery Agent uploads mandatory inspection image and submits operational inspection feedback
    dlv_hdr = auth_headers(client, TEST_DELIVERY_EMAIL, TEST_DELIVERY_PASSWORD)
    dlv_buf = io.BytesIO()
    Image.new("RGB", (240, 180), color=(180, 200, 220)).save(dlv_buf, format="PNG")
    dlv_buf.seek(0)
    dlv_ev = client.post(
        f"/api/v1/delivery/claims/{claim_id}/evidence",
        headers=dlv_hdr,
        data={"note": "Delivery doorstep parcel seal photo"},
        files={"file": ("doorstep_parcel.png", dlv_buf.read(), "image/png")},
    )
    assert dlv_ev.status_code == 201, dlv_ev.text
    dlv_ev_id = dlv_ev.json()["evidence_id"]

    fb_resp = client.post(
        f"/api/v1/delivery/claims/{claim_id}/feedback",
        headers=dlv_hdr,
        json={
            "inspection_status": "Mismatch / Missing Suspected",
            "product_condition": "Missing Parts / Empty",
            "packaging_condition": "Opened / Resealed",
            "tampering_or_usage_flag": "Tampered Seal",
            "observations": "Parcel weight measured 210g at pickup desk; box seal showed re-taping.",
            "evidence_ids": [dlv_ev_id],
        },
    )
    assert fb_resp.status_code == 201, fb_resp.text
    assert fb_resp.json()["claim"]["status"] == "READY_FOR_SUPERVISOR_REVIEW"

    # 15. Supervisor reviews both dossiers & records final REJECTED decision
    sup_hdr = auth_headers(client, "vikram.nair@returnshield.in", "Supervisor@1234")
    dossier_resp = client.get(f"/api/v1/supervisor/claims/{claim_id}", headers=sup_hdr)
    assert dossier_resp.status_code == 200
    assert dossier_resp.json()["can_finalize_decision"] is True

    dec_resp = client.post(
        f"/api/v1/supervisor/claims/{claim_id}/decision",
        headers=sup_hdr,
        json={
            "decision": "REJECTED",
            "justification": "Confirmed empty-box weight discrepancy (210g vs 1180g) and resealed parcel feedback.",
        },
    )
    assert dec_resp.status_code == 201, dec_resp.text
    assert test_db["supervisor_decisions"].find_one({"claim_id": claim_id}) is not None
    assert test_db["return_claims"].find_one({"claim_id": claim_id})["status"] == "REJECTED"

    # 16. Audit logs generated & hash chain verified
    audit_resp = client.get(f"/api/v1/audit-logs?record_ref={claim_id}", headers=analyst_hdr)
    assert audit_resp.status_code == 200
    event_types = {a["event_type"] for a in audit_resp.json()["items"]}
    assert "CLAIM_CREATED" in event_types
    assert "DELIVERY_AGENT_AUTO_ASSIGNED" in event_types
    assert "EVIDENCE_UPLOADED" in event_types
    assert "INVESTIGATION_EXECUTED" in event_types
    assert "INVESTIGATION_FORWARDED_TO_SUPERVISOR" in event_types
    assert "DELIVERY_AGENT_FEEDBACK_SUBMITTED" in event_types
    assert "SUPERVISOR_CLAIM_REJECTED" in event_types
    assert audit_resp.json()["chain_verification"]["verified"] is True

    # 17. Investigation report (JSON & PDF) generated
    rpt_resp = client.get(f"/api/v1/reports/{claim_id}", headers=analyst_hdr)
    assert rpt_resp.status_code == 200
    assert rpt_resp.json()["claim"]["claim_id"] == claim_id
    assert len(rpt_resp.json()["agent_executions"]) == 7

    pdf_resp = client.get(f"/api/v1/reports/{claim_id}/pdf", headers=analyst_hdr)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content[:4] == b"%PDF"
