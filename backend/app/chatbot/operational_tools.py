from typing import Any
from pymongo import DESCENDING
from pymongo.database import Database
from app.api.routes.delivery import _sanitize_claim_for_delivery_agent
from app.chatbot.security import extract_claim_ids, redact_secrets
from app.core.config import resolve_runtime_config
from app.cv.evidence import get_tesseract_version, is_tesseract_available
from app.database.mongodb import mongo_manager, serialize_doc


def gather_authorized_live_context(
    db: Database,
    *,
    user: dict[str, Any],
    query: str,
) -> dict[str, Any]:
    """
    Strictly read-only, role-scoped live MongoDB context lookups.
    Never accepts raw queries from the LLM and never exposes restricted fields across roles.
    """
    role = str(user.get("role") or "")
    user_code = str(user.get("user_code") or "")
    q_lower = (query or "").lower()
    claim_ids = extract_claim_ids(query)
    records: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    tools_used: list[str] = []

    # 1. Specific claim lookups (CLM-XXXX)
    for cid in claim_ids:
        claim = db["return_claims"].find_one({"claim_id": cid})
        if not claim:
            records.append({"tool": "lookup_authorized_claim", "claim_id": cid, "status": "not_found"})
            continue

        if role == "Delivery Agent":
            if claim.get("assigned_delivery_agent_id") != user_code:
                records.append({
                    "tool": "lookup_authorized_claim",
                    "claim_id": cid,
                    "access": "DENIED",
                    "reason": "Delivery Agents may only inspect claims assigned to their own account.",
                })
                tools_used.append(f"claim_rbac_denied:{cid}")
                continue
            sanitized = _sanitize_claim_for_delivery_agent(db, claim, user_code)
            # Explicitly drop internal customer info if present; keep only operational inspection details
            records.append({
                "tool": "lookup_delivery_claim",
                "claim_id": cid,
                "product_sku": sanitized.get("product_sku"),
                "product_name": sanitized.get("product_name"),
                "status": sanitized.get("status"),
                "delivery_feedback_status": sanitized.get("delivery_feedback_status"),
                "delivery_feedback_locked": sanitized.get("delivery_feedback_locked"),
                "delivery_feedback_reopened": sanitized.get("delivery_feedback_reopened"),
                "shipping_city": sanitized.get("shipping_city"),
                "outbound_weight_grams": sanitized.get("outbound_weight_grams"),
                "handling_instructions": sanitized.get("handling_instructions"),
            })
            sources.append({
                "title": f"Assigned Delivery Claim {cid}",
                "source_type": "live_operational_data",
                "reference": cid,
                "section": "Delivery Agent Operational View",
                "relevance": 1.0,
            })
            tools_used.append(f"delivery_claim:{cid}")
            continue

        # Analysts, Supervisors, Admin
        inv = db["investigations"].find_one({"claim_id": cid}, sort=[("completed_at", DESCENDING)])
        risk = db["risk_assessments"].find_one({"claim_id": cid}, sort=[("calculated_at", DESCENDING)])
        ev_count = db["evidence"].count_documents({"claim_id": cid})
        summary_rec: dict[str, Any] = {
            "tool": "lookup_authorized_claim",
            "claim_id": cid,
            "order_id": claim.get("order_id"),
            "product_sku": claim.get("product_sku"),
            "product_name": claim.get("product_name"),
            "refund_amount_inr": claim.get("refund_amount_inr"),
            "return_reason_category": claim.get("return_reason_category"),
            "status": claim.get("status"),
            "forwarded_to_supervisor": bool(claim.get("forwarded_to_supervisor")),
            "delivery_feedback_status": claim.get("delivery_feedback_status", "pending"),
            "evidence_count": ev_count,
            "risk_score": claim.get("risk_score"),
            "risk_category": claim.get("risk_category"),
        }
        if inv:
            summary_rec["latest_investigation"] = {
                "investigation_id": inv.get("investigation_id"),
                "risk_score": inv.get("risk_score"),
                "risk_category": inv.get("risk_category"),
                "recommended_action": inv.get("recommended_action"),
                "confidence": inv.get("confidence"),
            }
        if risk and isinstance(risk.get("factors"), list):
            summary_rec["top_risk_factors"] = [
                {
                    "factor_name": f.get("factor_name"),
                    "weighted_contribution": f.get("weighted_contribution"),
                    "is_missing": f.get("is_missing"),
                    "evidence_summary": f.get("evidence_summary"),
                }
                for f in risk.get("factors", [])[:5]
            ]

        # Analysts should NOT see confidential supervisor-only final decision override notes if restricted
        if role in ("Investigation Supervisor", "admin", "System Administrator"):
            sup_dec = db["supervisor_decisions"].find_one({"claim_id": cid}, sort=[("decided_at", DESCENDING)])
            fb = db["delivery_feedback"].find_one({"claim_id": cid, "is_active": True})
            if fb:
                summary_rec["delivery_feedback"] = {
                    "inspection_status": fb.get("inspection_status"),
                    "product_condition": fb.get("product_condition"),
                    "packaging_condition": fb.get("packaging_condition"),
                    "submitted_at": str(fb.get("submitted_at")),
                }
            if sup_dec:
                summary_rec["supervisor_decision"] = {
                    "decision": sup_dec.get("decision"),
                    "decided_by": sup_dec.get("decided_by_name"),
                    "decided_at": str(sup_dec.get("decided_at")),
                }

        records.append(serialize_doc(summary_rec) or summary_rec)
        sources.append({
            "title": f"Claim Record {cid}",
            "source_type": "live_operational_data",
            "reference": cid,
            "section": "MongoDB Return Claim & Investigation State",
            "relevance": 1.0,
        })
        tools_used.append(f"claim_lookup:{cid}")

    # 2. Assigned claims list ("my assigned claim", "my claims", "awaiting", "queue")
    wants_claim_list = any(
        kw in q_lower
        for kw in ("my assigned", "assigned claim", "my claim", "awaiting feedback", "pending claim", "open claim", "ready for review", "queue", "claims status", "imported claim", "recent claim")
    )
    if wants_claim_list:
        if role == "Delivery Agent":
            assigned = list(
                db["return_claims"]
                .find({"assigned_delivery_agent_id": user_code})
                .sort("updated_at", DESCENDING)
                .limit(6)
            )
            items = [
                {
                    "claim_id": c["claim_id"],
                    "product_name": c.get("product_name"),
                    "status": c.get("status"),
                    "delivery_feedback_status": c.get("delivery_feedback_status", "pending"),
                    "delivery_feedback_locked": bool(c.get("delivery_feedback_locked", False)),
                }
                for c in assigned
            ]
            records.append({"tool": "list_my_assigned_claims", "count": len(items), "claims": items})
            sources.append({
                "title": "Delivery Agent Assigned Queue",
                "source_type": "live_operational_data",
                "reference": user_code,
                "section": f"{len(items)} Assigned Claim(s)",
                "relevance": 0.95,
            })
            tools_used.append("delivery_queue")
        else:
            query_filter: dict[str, Any] = {}
            if "awaiting" in q_lower or "feedback" in q_lower:
                query_filter["status"] = "AWAITING_DELIVERY_AGENT_FEEDBACK"
            elif "ready" in q_lower or "review" in q_lower:
                query_filter["status"] = "READY_FOR_SUPERVISOR_REVIEW"
            queue = list(db["return_claims"].find(query_filter).sort("updated_at", DESCENDING).limit(6))
            items = [
                {
                    "claim_id": c["claim_id"],
                    "product_name": c.get("product_name"),
                    "status": c.get("status"),
                    "risk_score": c.get("risk_score"),
                    "risk_category": c.get("risk_category"),
                    "delivery_feedback_status": c.get("delivery_feedback_status", "pending"),
                }
                for c in queue
            ]
            total_claims = db["return_claims"].count_documents({})
            records.append({"tool": "list_authorized_claims", "total_claims": total_claims, "matching_sample": items})
            sources.append({
                "title": "Live Return Claims Snapshot",
                "source_type": "live_operational_data",
                "reference": "return_claims",
                "section": f"{len(items)} Recent Claims",
                "relevance": 0.9,
            })
            tools_used.append("claims_snapshot")

    # 3. System health & operational diagnostics (non-Delivery Agent, or general status check without secrets)
    wants_health = any(kw in q_lower for kw in ("health", "ocr status", "tesseract", "gemini status", "mongodb", "smtp status", "system status"))
    if wants_health and role != "Delivery Agent":
        ok, latency_ms, _err = mongo_manager.ping()
        runtime = resolve_runtime_config(db if ok else None)
        health_payload = {
            "tool": "system_health",
            "mongodb_connected": ok,
            "mongodb_latency_ms": latency_ms,
            "tesseract_ocr_available": is_tesseract_available(),
            "tesseract_version": get_tesseract_version(),
            "llm_provider": runtime["llm_provider"],
            "llm_model": runtime["llm_model"],
            "llm_configured": runtime["llm_api_key_configured"],
            "smtp_configured": runtime["smtp_configured"],
        }
        if role in ("admin", "System Administrator"):
            health_payload["collection_counts"] = {
                "return_claims": db["return_claims"].count_documents({}),
                "users": db["users"].count_documents({}),
                "chatbot_knowledge_documents": db["chatbot_knowledge_documents"].count_documents({}),
                "chatbot_document_chunks": db["chatbot_document_chunks"].count_documents({}),
            }
        records.append(health_payload)
        sources.append({
            "title": "System Health Telemetry",
            "source_type": "live_operational_data",
            "reference": "/api/v1/system/health",
            "section": "Runtime Capabilities",
            "relevance": 0.92,
        })
        tools_used.append("system_health")

    # Ensure zero accidental secret leakage
    cleaned_records = [serialize_doc(r) for r in records]
    return {
        "records": cleaned_records,
        "sources": sources,
        "tools_used": tools_used,
        "sanitized_text": redact_secrets(str(cleaned_records)) if cleaned_records else "",
    }
