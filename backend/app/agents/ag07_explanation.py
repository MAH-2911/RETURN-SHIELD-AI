from typing import Any
import httpx
from app.agents.base import BaseSpecialistAgent
from app.core.config import get_settings


class ExplanationAgent(BaseSpecialistAgent):
    agent_code = "AG-07"
    agent_name = "Explanation Agent"
    tools_used = ["deterministic_evidence_synthesizer", "optional_llm_adapter"]

    def _call_optional_llm(self, prompt_text: str) -> tuple[str | None, str | None]:
        settings = get_settings()
        provider = (settings.LLM_PROVIDER or "none").lower()
        api_key = (settings.LLM_API_KEY or "").strip()
        if provider == "none" or not api_key:
            return None, None

        base_url = settings.LLM_BASE_URL.strip()
        if not base_url:
            base_url = "https://openrouter.ai/api/v1" if provider == "openrouter" else "https://api.openai.com/v1"
        model = settings.LLM_MODEL.strip() or "gpt-4o-mini"

        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    f"{base_url.rstrip('/')}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "temperature": 0.1,
                        "max_tokens": 260,
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    "You summarize fraud-risk investigation findings objectively for human analysts. "
                                    "Never invent evidence, never alter risk scores, never state a customer is guilty of fraud."
                                ),
                            },
                            {"role": "user", "content": prompt_text},
                        ],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                text = data["choices"][0]["message"]["content"].strip()
                return text, None
        except Exception as exc:
            return None, str(exc)

    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        claim = context["claim"]
        upstream = context["upstream_outputs"]
        all_findings = context.get("all_findings", [])
        claim_id = claim["claim_id"]
        ref_id = f"REF-EX-{claim_id.split('-')[-1]}"

        risk_out = upstream.get("AG-05", {})
        policy_out = upstream.get("AG-06", {})
        assessment = risk_out.get("assessment", {})

        score = assessment.get("composite_score", 0.0)
        cat = assessment.get("risk_category", "Low")
        completeness = assessment.get("data_completeness", 0.0)
        confidence = assessment.get("confidence", 0.5)

        observed = [f for f in all_findings if f["classification"] == "OBSERVED"]
        inferred = [f for f in all_findings if f["classification"] == "INFERRED"]
        hypotheses = [f for f in all_findings if f["classification"] == "HYPOTHESIS"]

        top_reasons = [f["description"] for f in (observed + inferred)[:3]]
        reasons_text = " ".join(top_reasons) if top_reasons else "No significant suspicious indicators were identified."

        deterministic_summary = (
            f"Claim {claim_id} received a composite heuristic risk score of {score}/100 ({cat}) "
            f"with {confidence} confidence and {completeness}% data completeness. "
            f"{reasons_text} "
            f"Policy guidance ({policy_out.get('policy_version', 'POL-v4.2')}): {policy_out.get('recommended_action', 'Analyst Review')}. "
            "Human analyst review retains final decision-making authority; risk scores are supporting indicators, not proof of fraud."
        )

        llm_text, llm_error = self._call_optional_llm(
            f"Summarize concisely without altering numbers or making accusations:\n{deterministic_summary}"
        )
        final_summary = llm_text if llm_text else deterministic_summary
        fallback_used = llm_text is None

        findings = [{
            "finding_id": "FND-EX-01",
            "classification": "INFERRED",
            "description": (
                f"Compiled {len(observed)} OBSERVED, {len(inferred)} INFERRED, and {len(hypotheses)} HYPOTHESIS records "
                f"({'LLM-assisted' if not fallback_used else 'deterministic template'})."
            ),
            "source_ref": ref_id,
            "confidence": 0.90,
        }]

        return {
            "status": "completed",
            "inputs_summary": {
                "claim_id": claim_id,
                "upstream_findings_count": len(all_findings),
                "llm_mode": "external" if not fallback_used else "deterministic_fallback",
            },
            "outputs": {
                "executive_summary": final_summary,
                "deterministic_summary": deterministic_summary,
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
