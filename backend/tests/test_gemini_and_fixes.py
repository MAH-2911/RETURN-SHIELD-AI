import json
import time
from collections import deque
import httpx
from app.agents.ag07_explanation import ExplanationAgent
from app.core.config import get_settings
from app.main import _prune_rate_buckets, _rate_buckets
from tests.conftest import auth_headers


def _sample_ag07_context(db):
    return {
        "db": db,
        "investigation_id": "INV-GEM-TEST",
        "claim_id": "CLM-GEM-01",
        "claim": {
            "claim_id": "CLM-GEM-01",
            "customer_id": "CUST-1048",
            "order_id": "ORD-9041",
            "product_sku": "WH-400BLK",
            "product_name": "Wireless Headphones",
            "return_reason_category": "Empty Box Received",
            "return_reason_text": "Carton felt empty upon opening.",
            "refund_amount_inr": 4999.0,
        },
        "order": {"order_id": "ORD-9041", "order_value_inr": 4999.0},
        "product": {"sku": "WH-400BLK", "name": "Wireless Headphones"},
        "upstream_outputs": {
            "AG-01": {"summary": "Weight variance detected"},
            "AG-02": {"summary": "1 linked device cluster"},
            "AG-03": {"summary": "pHash mismatch 52%"},
            "AG-04": {"summary": "Return ratio 40%"},
            "AG-05": {
                "assessment": {
                    "composite_score": 68.5,
                    "risk_category": "High",
                    "confidence": 0.86,
                    "data_completeness": 100.0,
                    "critical_rule_applied": "High risk band",
                    "factors": [],
                    "missing_evidence": [],
                    "counter_evidence": ["UPI verified"],
                }
            },
            "AG-06": {
                "policy_version": "POL-v4.2",
                "recommended_action": "Request Additional Evidence",
                "triggered_rules": [{"rule_code": "POL-EVID-03", "message": "Photo verification required"}],
            },
        },
        "all_findings": [
            {
                "finding_id": "FND-CA-02",
                "classification": "OBSERVED",
                "description": "Courier weight discrepancy observed.",
                "source_ref": "REF-CA-01",
                "confidence": 0.9,
            }
        ],
    }


def test_ag07_gemini_structured_json_success(test_db, monkeypatch):
    test_db["system_config"].delete_many({})
    fake_key = "TEST_DUMMY_GEMINI_SECRET_999"
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_MODEL", "models/gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)
    get_settings.cache_clear()

    gemini_payload = {
        "investigation_summary": "Authoritative score is 68.5/100 (High). Courier weight variance and visual mismatch warrant analyst verification.",
        "key_findings": ["Courier inbound weight discrepancy observed on ORD-9041."],
        "suspicious_indicators": ["pHash mismatch 52%", "1 linked device cluster"],
        "supporting_evidence": ["UPI handle verified"],
        "evidence_gaps": ["Warehouse physical teardown pending"],
        "risk_explanation": "Score 68.5 falls inside High risk band based on upstream agent signals.",
        "recommended_action": "Request Additional Evidence",
        "confidence_or_uncertainty": "Confidence 0.86 with 100% data completeness; not standalone proof of fraud.",
        # Verify AG-07 overrides human_review_required back to True
        "human_review_required": False,
    }

    captured_headers = {}

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(gemini_payload)}]}}
                ]
            }

    def fake_post(self, url, headers=None, json=None, **kwargs):
        captured_headers.update(headers or {})
        assert "models/models/" not in url
        assert url.endswith("/models/gemini-3.5-flash-lite:generateContent")
        assert fake_key not in url
        return FakeResp()

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    try:
        res = ExplanationAgent().run(_sample_ag07_context(test_db))
        assert res.status == "completed"
        assert res.fallback_used is False
        assert res.outputs["explanation_source"] == "gemini"
        assert res.outputs["llm_model"] == "gemini-3.5-flash-lite"
        assert res.outputs["structured_explanation"]["human_review_required"] is True
        assert captured_headers.get("x-goog-api-key") == fake_key
        assert fake_key not in json.dumps(res.model_dump(), default=str)
    finally:
        get_settings.cache_clear()


def test_ag07_gemini_missing_key_and_error_fallbacks(test_db, monkeypatch):
    test_db["system_config"].delete_many({})
    # 1. Missing key -> deterministic fallback
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    try:
        res = ExplanationAgent().run(_sample_ag07_context(test_db))
        assert res.status == "completed"
        assert res.fallback_used is True
        assert res.outputs["explanation_source"] == "deterministic_fallback"
        assert "GEMINI_API_KEY" in (res.outputs["llm_error"] or "")
    finally:
        get_settings.cache_clear()

    # 2. Timeout, invalid JSON, 401, 404, 429, 503 -> deterministic fallback without crashing or leaking secret
    fake_key = "SECRET_NEVER_LEAK_TOKEN_ABC"
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)
    get_settings.cache_clear()

    class MockStatusResp:
        def __init__(self, code, payload):
            self.status_code = code
            self._payload = payload

        def json(self):
            return self._payload

    try:
        scenarios = [
            lambda *a, **k: (_ for _ in ()).throw(httpx.ReadTimeout("timeout")),
            lambda *a, **k: MockStatusResp(401, {}),
            lambda *a, **k: MockStatusResp(404, {}),
            lambda *a, **k: MockStatusResp(429, {}),
            lambda *a, **k: MockStatusResp(503, {}),
            lambda *a, **k: MockStatusResp(200, {"candidates": [{"content": {"parts": [{"text": "NOT VALID JSON"}]}}]}),
            lambda *a, **k: MockStatusResp(200, {"candidates": []}),
        ]
        for fn in scenarios:
            monkeypatch.setattr(httpx.Client, "post", fn)
            res = ExplanationAgent().run(_sample_ag07_context(test_db))
            assert res.status == "completed"
            assert res.fallback_used is True
            assert res.outputs["explanation_source"] == "deterministic_fallback"
            assert res.outputs["llm_error"]
            assert fake_key not in res.outputs["llm_error"]
            assert len(res.outputs["executive_summary"]) > 20
    finally:
        get_settings.cache_clear()


def test_customer_order_crud_and_authenticated_media_and_settings(client):
    admin_hdr = auth_headers(client, "admin@returnshield.in", "Admin@1234")
    ana_hdr = auth_headers(client, "ananya.sharma@returnshield.in", "Analyst@1234")

    # 1. Customer & Order PATCH + DELETE
    c_resp = client.post(
        "/api/v1/customers",
        headers=ana_hdr,
        json={
            "full_name": "CRUD Test Customer",
            "email": "crud.cust@example.in",
            "city": "Bengaluru",
            "pin_code": "560001",
            "address_line": "12 MG Road, Bengaluru",
            "is_synthetic": True,
        },
    )
    assert c_resp.status_code == 201
    cid = c_resp.json()["customer_id"]

    c_patch = client.patch(
        f"/api/v1/customers/{cid}",
        headers=ana_hdr,
        json={"city": "Mysuru", "pin_code": "570001"},
    )
    assert c_patch.status_code == 200
    assert c_patch.json()["city"] == "Mysuru"

    o_resp = client.post(
        "/api/v1/orders",
        headers=ana_hdr,
        json={
            "customer_id": cid,
            "sku": "WH-400BLK",
            "order_value_inr": 4999.0,
            "outbound_weight_grams": 520.0,
            "is_synthetic": True,
        },
    )
    assert o_resp.status_code == 201
    oid = o_resp.json()["order_id"]

    o_patch = client.patch(
        f"/api/v1/orders/{oid}",
        headers=ana_hdr,
        json={"outbound_weight_grams": 540.0, "shipping_city": "Mysuru"},
    )
    assert o_patch.status_code == 200
    assert o_patch.json()["outbound_weight_grams"] == 540.0

    # Customer cannot be deleted while linked order exists (409 Conflict)
    assert client.delete(f"/api/v1/customers/{cid}", headers=ana_hdr).status_code == 409
    assert client.delete(f"/api/v1/orders/{oid}", headers=ana_hdr).status_code == 204
    assert client.delete(f"/api/v1/customers/{cid}", headers=ana_hdr).status_code == 204

    # 2. Image endpoints require authentication
    assert client.get("/api/v1/products/WH-400BLK/reference-image").status_code == 401
    assert client.get("/api/v1/products/WH-400BLK/reference-image", headers=ana_hdr).status_code == 200
    ev_list = client.get("/api/v1/evidence/CLM-2085", headers=ana_hdr).json()["items"]
    if ev_list:
        ev_id = ev_list[0]["evidence_id"]
        assert client.get(f"/api/v1/evidence/file/{ev_id}").status_code == 401
        assert client.get(f"/api/v1/evidence/file/{ev_id}", headers=ana_hdr).status_code == 200

    # 3. Regex special characters safely escaped
    for path in (
        "/api/v1/claims?search=.*%2B%3F[unclosed",
        "/api/v1/customers?search=(foo|bar[",
        "/api/v1/audit-logs?record_ref=[bad*regex",
    ):
        assert client.get(path, headers=ana_hdr).status_code == 200

    # 4. System Settings handles all SystemSettingsUpdate fields & persists cleanly
    patch_set = client.patch(
        "/api/v1/system/settings",
        headers=admin_hdr,
        json={
            "llm_provider": "gemini",
            "llm_model": "gemini-3.5-flash-lite",
            "rate_limit_rpm": 300,
            "enable_ocr": True,
            "enable_isolation_forest": True,
            "high_risk_min": 60,
            "critical_risk_min": 80,
        },
    )
    assert patch_set.status_code == 200
    assert patch_set.json()["runtime"]["llm_provider"] == "gemini"
    assert patch_set.json()["runtime"]["rate_limit_rpm"] == 300
    # Restore default 'none' so subsequent tests remain isolated
    client.patch("/api/v1/system/settings", headers=admin_hdr, json={"llm_provider": "none", "rate_limit_rpm": 240})

    # 5. Rate limiter stale-IP eviction works
    now = time.time()
    _rate_buckets["198.51.100.77"] = deque([now - 120.0])
    _prune_rate_buckets(now, window_sec=60.0)
    assert "198.51.100.77" not in _rate_buckets
