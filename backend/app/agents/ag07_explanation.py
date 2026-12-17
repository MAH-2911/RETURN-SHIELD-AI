import json
import logging
from typing import Any
import httpx
from pydantic import ValidationError
from app.agents.base import BaseSpecialistAgent
from app.core.config import get_settings, resolve_runtime_config
from app.schemas.investigation import StructuredExplanationOut

logger = logging.getLogger("return_shield_ai.ag07")

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"


def _normalize_gemini_model(model: str | None) -> str:
    clean = (model or DEFAULT_GEMINI_MODEL).strip()
    if clean.startswith("models/"):
        clean = clean[len("models/"):]
    return clean or DEFAULT_GEMINI_MODEL

# Gemini REST API OpenAPI 3.0 responseSchema (uppercase type names required by v1beta REST)
GEMINI_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "investigation_summary": {
            "type": "STRING",
            "description": "Concise neutral narrative summarizing factual signals, risk score context, and evidence gaps without accusing the customer.",
        },
        "key_findings": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "Top observed or inferred findings derived strictly from upstream agent outputs.",
        },
        "suspicious_indicators": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "Suspicious risk signals identified by AG-01 through AG-06.",
        },
        "supporting_evidence": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "Neutral or counter-evidence and physical/OCR/graph evidence references provided by agents.",
        },
        "evidence_gaps": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "Missing evidence, insufficient customer history, or unverified aspects.",
        },
        "risk_explanation": {
            "type": "STRING",
            "description": "Explanation of why the authoritative deterministic risk score and band were assigned.",
        },
        "recommended_action": {
            "type": "STRING",
            "description": "Actionable recommendation aligned with AG-06 policy guidance.",
        },
        "confidence_or_uncertainty": {
            "type": "STRING",
            "description": "Statement of confidence, data completeness, and investigative uncertainty.",
        },
        "human_review_required": {
            "type": "BOOLEAN",
            "description": "Must always remain true so a human investigator retains final decision authority.",
        },
    },
    "propertyOrdering": [
        "investigation_summary",
        "key_findings",
        "suspicious_indicators",
        "supporting_evidence",
        "evidence_gaps",
        "risk_explanation",
        "recommended_action",
        "confidence_or_uncertainty",
        "human_review_required",
    ],
    "required": [
        "investigation_summary",
        "key_findings",
        "suspicious_indicators",
        "supporting_evidence",
        "evidence_gaps",
        "risk_explanation",
        "recommended_action",
        "confidence_or_uncertainty",
        "human_review_required",
    ],
}


def _sanitize_error(exc_or_msg: Any) -> str:
    """Ensure API keys or sensitive query strings are never leaked in error text or logs."""
    msg = str(exc_or_msg or "Unknown LLM error")
    settings = get_settings()
    for secret in (settings.GEMINI_API_KEY, settings.LLM_API_KEY):
        clean = (secret or "").strip()
        if clean and clean in msg:
            msg = msg.replace(clean, "[REDACTED]")
    return msg[:300]


class ExplanationAgent(BaseSpecialistAgent):
    agent_code = "AG-07"
    agent_name = "Explanation Agent"
    tools_used = ["deterministic_evidence_synthesizer", "gemini_structured_explainer", "optional_llm_adapter"]

    def _build_structured_context(
        self,
        *,
        claim: dict[str, Any],
        order: dict[str, Any] | None,
        product: dict[str, Any] | None,
        upstream: dict[str, Any],
        all_findings: list[dict[str, Any]],
    ) -> dict[str, Any]:
        risk_out = upstream.get("AG-05", {})
        policy_out = upstream.get("AG-06", {})
        assessment = risk_out.get("assessment", {})
        ag01 = upstream.get("AG-01", {})
        ag02 = upstream.get("AG-02", {})
        ag03 = upstream.get("AG-03", {})
        ag04 = upstream.get("AG-04", {})

        return {
            "claim_id": claim.get("claim_id"),
            "return_reason_category": claim.get("return_reason_category"),
            "return_reason_text": claim.get("return_reason_text"),
            "refund_amount_inr": claim.get("refund_amount_inr"),
            "order_id": (order or {}).get("order_id") or claim.get("order_id"),
            "order_value_inr": (order or {}).get("order_value_inr"),
            "product_sku": (product or {}).get("sku") or claim.get("product_sku"),
            "product_name": (product or {}).get("name") or claim.get("product_name"),
            "authoritative_risk_score": assessment.get("composite_score", 0.0),
            "authoritative_risk_category": assessment.get("risk_category", "Low"),
            "confidence": assessment.get("confidence", 0.5),
            "data_completeness_pct": assessment.get("data_completeness", 0.0),
            "critical_rule_applied": assessment.get("critical_rule_applied", ""),
            "risk_factors": [
                {
                    "factor": f.get("factor_name"),
                    "weight_pct": f.get("weight_percent"),
                    "raw_score": f.get("raw_factor_score"),
                    "contribution": f.get("weighted_contribution"),
                    "is_missing": f.get("is_missing"),
                    "summary": f.get("evidence_summary"),
                }
                for f in assessment.get("factors", [])
            ],
            "missing_evidence": assessment.get("missing_evidence", []),
            "counter_evidence": assessment.get("counter_evidence", []),
            "policy_guidance": {
                "policy_version": policy_out.get("policy_version", "POL-v4.2"),
                "recommended_action": policy_out.get("recommended_action", "Analyst Review"),
                "triggered_rules": policy_out.get("triggered_rules", []),
            },
            "agent_summaries": {
                "AG-01_claim": ag01.get("summary"),
                "AG-02_graph": ag02.get("summary"),
                "AG-03_visual": ag03.get("summary"),
                "AG-04_behavioral": ag04.get("summary"),
            },
            "findings": [
                {
                    "id": f.get("finding_id"),
                    "classification": f.get("classification"),
                    "description": f.get("description"),
                    "source_ref": f.get("source_ref"),
                }
                for f in all_findings[:15]
            ],
        }

    def _build_deterministic_structured(
        self,
        *,
        ctx_data: dict[str, Any],
        observed: list[dict[str, Any]],
        inferred: list[dict[str, Any]],
        hypotheses: list[dict[str, Any]],
    ) -> StructuredExplanationOut:
        claim_id = ctx_data["claim_id"]
        score = ctx_data["authoritative_risk_score"]
        cat = ctx_data["authoritative_risk_category"]
        completeness = ctx_data["data_completeness_pct"]
        confidence = ctx_data["confidence"]
        rec_action = ctx_data["policy_guidance"]["recommended_action"]
        pol_ver = ctx_data["policy_guidance"]["policy_version"]

        top_reasons = [f["description"] for f in (observed + inferred)[:3]]
        reasons_text = " ".join(top_reasons) if top_reasons else "No significant suspicious indicators were identified."
        summary = (
            f"Claim {claim_id} received a composite heuristic risk score of {score}/100 ({cat}) "
            f"with {confidence} confidence and {completeness}% data completeness. "
            f"{reasons_text} "
            f"Policy guidance ({pol_ver}): {rec_action}. "
            "Human analyst review retains final decision-making authority; risk scores are supporting indicators, not proof of fraud."
        )

        suspicious = [f["description"] for f in (observed + inferred + hypotheses) if f.get("description")][:6]
        supporting = list(ctx_data.get("counter_evidence") or [])
        if ctx_data["agent_summaries"].get("AG-03_visual"):
            supporting.append(str(ctx_data["agent_summaries"]["AG-03_visual"]))
        gaps = list(ctx_data.get("missing_evidence") or [])
        if not gaps:
            gaps = ["No primary data gaps flagged; physical warehouse verification remains final confirmation."]

        return StructuredExplanationOut(
            investigation_summary=summary,
            key_findings=[f["description"] for f in observed[:5]] or [summary],
            suspicious_indicators=suspicious or ["No strong fraud indicators detected."],
            supporting_evidence=supporting or ["Standard claim and order metadata linked in MongoDB."],
            evidence_gaps=gaps,
            risk_explanation=(
                f"Authoritative 5-factor heuristic score is {score}/100 ({cat}). "
                f"{ctx_data.get('critical_rule_applied', '')}"
            ).strip(),
            recommended_action=str(rec_action),
            confidence_or_uncertainty=(
                f"Confidence={confidence}, Data Completeness={completeness}%. "
                "Indicators summarize probabilistic and heuristic signals only and do not establish fraud intent."
            ),
            human_review_required=True,
        )

    def _call_gemini(self, *, prompt_payload: dict[str, Any], model: str, api_key: str) -> tuple[StructuredExplanationOut | None, str | None]:
        normalized_model = _normalize_gemini_model(model)
        url = f"{GEMINI_API_BASE}/models/{normalized_model}:generateContent"
        system_instruction = (
            "You are AG-07 Explanation Agent for Return Shield AI, an e-commerce return-fraud triage workbench. "
            "Analyze ONLY the structured agent outputs provided. Strict rules:\n"
            "1. NEVER invent customer details, order IDs, OCR text, evidence, or risk scores.\n"
            "2. NEVER alter or override the authoritative_risk_score, authoritative_risk_category, or recommended_action.\n"
            "3. NEVER declare a customer guilty of fraud or automatically approve/reject a refund.\n"
            "4. Distinguish confirmed facts, suspicious indicators, and evidence gaps/uncertainty.\n"
            "5. Always set human_review_required to true."
        )
        request_body = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                "Synthesize the structured investigation outputs below into the required JSON schema "
                                "for the human fraud analyst:\n"
                                + json.dumps(prompt_payload, ensure_ascii=False, default=str)
                            )
                        }
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.15,
                "maxOutputTokens": 1500,
                "responseMimeType": "application/json",
                "responseSchema": GEMINI_RESPONSE_SCHEMA,
            },
        }

        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    url,
                    headers={
                        "x-goog-api-key": api_key,
                        "Content-Type": "application/json",
                    },
                    json=request_body,
                )
        except httpx.TimeoutException:
            return None, "Gemini API request timed out; deterministic fallback used."
        except httpx.RequestError as exc:
            return None, f"Gemini network error ({type(exc).__name__}); deterministic fallback used."
        except Exception as exc:
            return None, _sanitize_error(exc)

        if resp.status_code in (401, 403):
            return None, f"Gemini authentication failed (HTTP {resp.status_code}); verify GEMINI_API_KEY."
        if resp.status_code == 404:
            return None, f"Configured Gemini model '{normalized_model}' unavailable (HTTP 404); deterministic fallback used."
        if resp.status_code == 429:
            return None, "Gemini API rate limit or quota reached (HTTP 429); deterministic fallback used."
        if resp.status_code == 503:
            return None, f"Configured Gemini model '{normalized_model}' temporarily unavailable (HTTP 503); deterministic fallback used."
        if resp.status_code >= 400:
            return None, f"Gemini API returned HTTP {resp.status_code}; deterministic fallback used."

        try:
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                return None, "Gemini returned empty candidates list; deterministic fallback used."
            parts = ((candidates[0].get("content") or {}).get("parts")) or []
            raw_text = "".join(str(p.get("text", "")) for p in parts).strip()
            if not raw_text:
                return None, "Gemini returned empty response text; deterministic fallback used."
            parsed_json = json.loads(raw_text)
            if not isinstance(parsed_json, dict):
                return None, "Gemini structured response was not a JSON object."
            # Enforce authoritative guardrails regardless of model payload
            parsed_json["human_review_required"] = True
            validated = StructuredExplanationOut(**parsed_json)
            return validated, None
        except (json.JSONDecodeError, ValidationError, KeyError, TypeError, ValueError) as exc:
            return None, f"Invalid structured Gemini response ({type(exc).__name__}); deterministic fallback used."

    def _call_openai_compatible(
        self,
        *,
        provider: str,
        model: str,
        api_key: str,
        base_url: str,
        deterministic_summary: str,
    ) -> tuple[str | None, str | None]:
        resolved_base = (base_url or "").strip() or (
            "https://openrouter.ai/api/v1" if provider == "openrouter" else "https://api.openai.com/v1"
        )
        resolved_model = model or "gpt-4o-mini"
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    f"{resolved_base.rstrip('/')}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": resolved_model,
                        "temperature": 0.1,
                        "max_tokens": 300,
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    "You summarize fraud-risk investigation findings objectively for human analysts. "
                                    "Never invent evidence, never alter risk scores, never state a customer is guilty of fraud."
                                ),
                            },
                            {"role": "user", "content": deterministic_summary},
                        ],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                text = data["choices"][0]["message"]["content"].strip()
                if not text:
                    return None, "Empty OpenAI-compatible response; deterministic fallback used."
                return text, None
        except Exception as exc:
            return None, _sanitize_error(exc)

    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        db = context.get("db")
        claim = context["claim"]
        order = context.get("order")
        product = context.get("product")
        upstream = context["upstream_outputs"]
        all_findings = context.get("all_findings", [])
        claim_id = claim["claim_id"]
        ref_id = f"REF-EX-{claim_id.split('-')[-1]}"

        observed = [f for f in all_findings if f["classification"] == "OBSERVED"]
        inferred = [f for f in all_findings if f["classification"] == "INFERRED"]
        hypotheses = [f for f in all_findings if f["classification"] == "HYPOTHESIS"]

        ctx_data = self._build_structured_context(
            claim=claim,
            order=order,
            product=product,
            upstream=upstream,
            all_findings=all_findings,
        )
        deterministic_structured = self._build_deterministic_structured(
            ctx_data=ctx_data,
            observed=observed,
            inferred=inferred,
            hypotheses=hypotheses,
        )

        settings = get_settings()
        runtime = resolve_runtime_config(db)
        provider = runtime["llm_provider"]
        model = _normalize_gemini_model(runtime["llm_model"]) if provider == "gemini" else (runtime["llm_model"] or DEFAULT_GEMINI_MODEL)

        structured_out = deterministic_structured
        final_summary = deterministic_structured.investigation_summary
        fallback_used = True
        explanation_source = "deterministic_fallback"
        llm_error: str | None = None

        if provider == "gemini":
            gemini_key = (settings.GEMINI_API_KEY or settings.LLM_API_KEY or "").strip()
            if not gemini_key:
                llm_error = "GEMINI_API_KEY not configured in local environment; deterministic fallback used."
            else:
                gemini_res, llm_error = self._call_gemini(
                    prompt_payload=ctx_data,
                    model=model,
                    api_key=gemini_key,
                )
                if gemini_res is not None:
                    structured_out = gemini_res
                    final_summary = gemini_res.investigation_summary
                    fallback_used = False
                    explanation_source = "gemini"
        elif provider in ("openai", "openrouter"):
            ext_key = (settings.LLM_API_KEY or "").strip()
            if not ext_key:
                llm_error = "LLM_API_KEY not configured in local environment; deterministic fallback used."
            else:
                llm_text, llm_error = self._call_openai_compatible(
                    provider=provider,
                    model=model,
                    api_key=ext_key,
                    base_url=settings.LLM_BASE_URL,
                    deterministic_summary=deterministic_structured.investigation_summary,
                )
                if llm_text:
                    final_summary = llm_text
                    structured_out = deterministic_structured.model_copy(
                        update={"investigation_summary": llm_text}
                    )
                    fallback_used = False
                    explanation_source = provider

        if llm_error:
            logger.info("AG-07 fallback on %s (%s): %s", claim_id, provider, llm_error)

        mode_label = (
            f"Gemini ({model})" if explanation_source == "gemini"
            else f"{explanation_source} ({model})" if not fallback_used
            else "deterministic template"
        )
        findings = [{
            "finding_id": "FND-EX-01",
            "classification": "INFERRED",
            "description": (
                f"Compiled {len(observed)} OBSERVED, {len(inferred)} INFERRED, and {len(hypotheses)} HYPOTHESIS records "
                f"({mode_label})."
            ),
            "source_ref": ref_id,
            "confidence": 0.90,
        }]

        return {
            "status": "completed",
            "inputs_summary": {
                "claim_id": claim_id,
                "upstream_findings_count": len(all_findings),
                "llm_mode": explanation_source,
                "llm_provider": provider,
                "llm_model": model,
            },
            "outputs": {
                "executive_summary": final_summary,
                "deterministic_summary": deterministic_structured.investigation_summary,
                "structured_explanation": structured_out.model_dump(),
                "explanation_source": explanation_source,
                "llm_provider": provider,
                "llm_model": model,
                "observed_count": len(observed),
                "inferred_count": len(inferred),
                "hypothesis_count": len(hypotheses),
                "llm_error": llm_error,
                "summary": findings[0]["description"],
            },
            "findings": findings,
            "evidence_refs": [ref_id],
            "fallback_used": fallback_used,
        }
