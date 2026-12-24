# RETURN SHIELD AI — GOOGLE GEMINI API INTEGRATION & CONFIGURATION GUIDE

**Project:** RETURN SHIELD AI (`C:\RETURN-SHIELD-AI`)  
**Target Agent:** `AG-07` Explanation Agent ([ag07_explanation.py](file:///c:/RETURN-SHIELD-AI/backend/app/agents/ag07_explanation.py))  
**Supported Model Identifier:** `gemini-2.5-flash` (verified against official Google Gemini `v1beta` REST documentation)  
**Endpoint:** `POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`  

---

## 1. Architecture Summary

- Google Gemini is integrated strictly inside **AG-07 (Explanation Agent)** alongside the existing deterministic template engine and optional OpenAI/OpenRouter adapter.
- The preceding six agents (`AG-01` Claim Analysis, `AG-02` Graph Investigation, `AG-03` Visual Evidence + Tesseract OCR, `AG-04` Isolation Forest Behavioral Analysis, `AG-05` Risk Intelligence Weighted Scorer, `AG-06` Policy Recommendation Engine) remain **authoritative** and unchanged in decision ownership.
- **Data Flow:**
  1. `orchestrator.py` runs `AG-01` through `AG-06`, collecting typed findings (`OBSERVED`, `INFERRED`, `HYPOTHESIS`), risk factor breakdowns, policy rules, counter-evidence, and evidence gaps.
  2. `AG-07` serializes those structured upstream facts into a strict prompt payload and sends it to Gemini using `generationConfig.responseMimeType = "application/json"` and `generationConfig.responseSchema = GEMINI_RESPONSE_SCHEMA` (`StructuredExplanationOut`).
  3. Every Gemini response is parsed and validated with Pydantic (`StructuredExplanationOut`), and `human_review_required` is unconditionally forced to `True`.
  4. On any missing key, HTTP error (`401`/`403`/`404`/`429`), timeout (`12s`), invalid JSON, or schema error, `AG-07` logs a sanitized message (`[REDACTED]` secret scrubbing) and transparently falls back to deterministic evidence synthesis (`explanation_source: "deterministic_fallback"`).

---

## 2. Step-by-Step Local Configuration (Manual Action Required)

1. Generate your personal API key at Google AI Studio:  
   `https://aistudio.google.com/apikey`
2. Create `C:\RETURN-SHIELD-AI\.env` (or `C:\RETURN-SHIELD-AI\backend\.env`) by copying `.env.example` (`.env` is already ignored by `.gitignore`).
3. Set the following variables in `.env`:

```env
LLM_PROVIDER="gemini"
LLM_MODEL="gemini-2.5-flash"
GEMINI_API_KEY="YOUR_REAL_GEMINI_API_KEY_HERE"
LLM_API_KEY=""
LLM_BASE_URL=""
```

*(Note: Never commit `.env`, never paste API keys into chat, and never put keys inside `frontend/` code. `ag07_explanation.py` checks `GEMINI_API_KEY` first, and falls back to `LLM_API_KEY` if `LLM_PROVIDER="gemini"`.)*

4. Restart the FastAPI backend so `Settings` reloads `.env` (or verify/switch `AG-07 LLM Provider` in **System Settings** as Admin).

---

## 3. Verifying Real Gemini Integration (After Adding Your Key)

Once you add `GEMINI_API_KEY` to `.env` and restart Uvicorn:

1. **Check Health Endpoint (no secret exposed):**
   ```powershell
   curl.exe -s http://127.0.0.1:8000/api/v1/system/health
   ```
   Confirm `"llm_provider": "gemini"`, `"llm_model": "gemini-2.5-flash"`, and `"gemini_api_key_configured": true`.
2. **Check System Settings UI (`/settings`):**
   - `AG-07 LLM Adapter` displays `gemini (gemini-2.5-flash)`.
   - `GEMINI_API_KEY Status` displays `Configured in local .env (hidden)`.
3. **Run an Investigation in Workstation (`/workstation/CLM-2085`):**
   - Click **Re-Run 7-Agent Investigation**.
   - Verify the explanation badge updates from **Deterministic Fallback** to **Gemini (`gemini-2.5-flash`)** and displays **Key Findings** and **Evidence Gaps & Uncertainty**.
4. **Test Fallback Behavior:**
   - As Admin on `/settings`, temporarily switch `AG-07 LLM Provider` to `none` (or clear the key in `.env`), save, and re-run **Re-Run 7-Agent Investigation**. Confirm **Deterministic Fallback** activates cleanly without failing the workflow.

---

## 4. Strict Guardrails Enforced in AG-07

- Risk scores (`composite_score`, `risk_category`) come strictly from `AG-05` (`risk_engine/scorer.py`).
- Policy recommendations come strictly from `AG-06` (`policies/engine.py`).
- Gemini is sent via `x-goog-api-key` HTTP header (never in query strings) so URLs and error logs cannot leak credentials.
- `_sanitize_error()` scrubs `GEMINI_API_KEY` and `LLM_API_KEY` before returning or logging any failure string.

---

## 5. Current Status Transparency

- **Gemini Integration Implemented:** **YES** (`config.py`, `investigation.py`, `ag07_explanation.py`, `orchestrator.py`, `system.py`, `report_service.py`, `WorkstationPage.tsx`, `SystemSettingsPage.tsx`, `.env.example`, `docker-compose.yml`).
- **Gemini Schema & Error Fallbacks Tested (Mocked HTTP):** **YES** (`test_ag07_gemini_structured_json_success` & `test_ag07_gemini_missing_key_and_error_fallbacks` passed in Pytest).
- **Deterministic Fallback Verified Live:** **YES** (`Deterministic Fallback` badge verified on `/workstation/CLM-2085` in Chromium with `GEMINI_KEY: False`).
- **Real External Gemini API Request Tested:** **PENDING MANUAL `.env` CONFIGURATION** (`GEMINI_API_KEY` is intentionally empty in `.env.example` and no local `.env` exists yet).
