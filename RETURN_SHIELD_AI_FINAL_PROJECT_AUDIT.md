# RETURN SHIELD AI — FINAL TECHNICAL PROJECT AUDIT

**Project:** RETURN SHIELD AI: An Agentic E-Commerce Return Fraud Investigation & Risk Intelligence Platform  
**Location:** `C:\RETURN-SHIELD-AI`  
**Audit & Verification Date:** 2026-12-17  

---

## 1. Project Overview & Strict AI Governance

Return Shield AI implements an end-to-end academic e-commerce return-fraud investigation lifecycle (**DETECT -> INVESTIGATE -> EXPLAIN -> PREVENT -> LEARN**) built for Indian retail operations (INR currency, courier manifests, UPI verification context). Automated heuristics, computer vision metrics, graph clusters, Isolation Forest outliers, and Google Gemini explanations act **strictly as decision-support signals**: missing evidence or missing EXIF never penalizes a claim, calibrated probabilities are withheld pending real post-dispute labels, and authorized human analysts retain final adjudication authority.

---

## 2. Technology Stack

- **Frontend:** React `18.3.1`, TypeScript `~5.7.2`, Vite `6.4.6` (lazy route code-splitting + `/api` dev/preview proxy), Tailwind CSS `3.4.17` (`@tailwindcss/forms`), React Router `7.1.1`, TanStack Query `5.64.2`, Recharts `2.15.0`, Cytoscape.js `3.30.4`, Lucide React `0.469.0`.
- **Backend:** Python `3.14.0`, FastAPI `0.115.6`, Uvicorn `0.34.0`, Pydantic `2.12.5`, Pydantic-Settings `2.7.1`, PyMongo `4.16.0`, PyJWT `2.11.0` (`HS256`), Argon2-cffi `23.1.0` (`Argon2id`), ReportLab `4.3.1`, HTTPX `0.28.1`.
- **AI, ML, Graph & Vision (CPU-Only):** Google Gemini `v1beta` REST (`gemini-2.5-flash` structured JSON + deterministic fallback), Scikit-learn `1.8.0` (`IsolationForest`), NumPy `2.4.3`, Pandas `2.3.3`, NetworkX `3.6.1`, OpenCV `4.11.0.86`, ImageHash `4.3.2`, Pillow `>=12.0.0`, Pytesseract `0.3.13` + native Tesseract OCR `5.5.3.20260724`.
- **Database:** Local MongoDB `8.0.4` (`127.0.0.1:27017`, `return_shield_ai` dev DB + isolated `return_shield_ai_test` test DB).
- **Testing:** Pytest `8.3.5` (`22` backend tests), Vitest `2.1.8` + React Testing Library (`7` frontend tests), Postman collection (`test/return_shield_ai.postman_collection.json`).

---

## 3. Project Folder Structure

```text
C:\RETURN-SHIELD-AI/
|-- .env.example
|-- .gitignore
|-- PROJECT_STATUS.md
|-- README.md
|-- docker-compose.yml
|-- RETURN_SHIELD_AI_FINAL_PROJECT_AUDIT.md
|-- RETURN_SHIELD_AI_FINAL_PROJECT_AUDIT.pdf
|-- RETURN_SHIELD_AI_FINAL_MODULE_STATUS.csv
|-- RETURN_SHIELD_AI_FINAL_TEST_RESULTS.md
|-- RETURN_SHIELD_AI_FINAL_REMAINING_TASKS.md
|-- RETURN_SHIELD_AI_GEMINI_INTEGRATION_GUIDE.md
|-- backend/
|   |-- Dockerfile, requirements.txt, test_ocr.py
|   |-- scripts/seed_db.py
|   |-- tests/ (conftest.py + 7 test suites, 22 test cases)
|   \-- app/
|       |-- main.py (rate limiter with deque eviction, CORS, 17 API routers)
|       |-- agents/ (base.py, orchestrator.py, ag01_claim..ag07_explanation)
|       |-- api/ (deps.py + 17 routes/)
|       |-- audit/logger.py (SHA-256 hash chain)
|       |-- core/ (config.py + resolve_runtime_config, security.py)
|       |-- cv/evidence.py (pHash/dHash/aHash, OpenCV, Tesseract OCR + deskew)
|       |-- database/mongodb.py (15+ collections & unique indexes)
|       |-- graph/network.py (NetworkX cluster analyzer)
|       |-- ml/behavioral.py (IsolationForest + <3 order guardrail)
|       |-- policies/engine.py
|       |-- risk_engine/scorer.py
|       |-- schemas/ (auth.py, domain.py, investigation.py)
|       \-- services/ (seed_service.py, report_service.py, simulation_service.py)
|-- frontend/
|   |-- Dockerfile, package.json, tailwind.config.js, vite.config.ts
|   \-- src/
|       |-- App.tsx (React.lazy code-splitting across 14 protected pages)
|       |-- api/client.ts (proxy base + rs:auth-revoked event)
|       |-- components/ (AuthImage.tsx, RiskBadge.tsx)
|       |-- context/AuthContext.tsx
|       |-- layouts/AppShell.tsx (scrollable sidebar + Admin badge)
|       |-- pages/ (All 15 Stitch-aligned UI screens)
|       |-- test/ (setup.ts, App.test.tsx - 7 Vitest tests)
|       \-- types/api.ts, utils/format.ts
|-- data/ (catalog/ SKUs + uploads/ evidence images)
|-- design/ (Google Stitch reference HTMLs & design system)
|-- docs/ (ARCHITECTURE.md, DEMO_GUIDE.md)
\-- test/ (return_shield_ai.postman_collection.json)
```

---

## 4. Complete System Architecture & Seven Specialist Agents

`backend/app/agents/orchestrator.py` coordinates `AG-01`..`AG-07` sequentially using a shared `context` object (`claim`, `customer`, `order`, `product`, `policy`, `runtime_config`, `upstream_outputs`, `all_findings`). Each agent extends `BaseSpecialistAgent` (`base.py`), records timing, tools, evidence references, and typed findings (`OBSERVED`, `INFERRED`, `HYPOTHESIS`), and degrades safely without aborting the workflow.

| Agent | File & Responsibilities | Inputs -> Outputs | Algorithm / Model | Status |
|---|---|---|---|---|
| **AG-01: Claim Analysis** | `ag01_claim.py` — Order/refund parity, inbound vs outbound weight variance, prior claim text similarity (`SequenceMatcher`), OCR Order ID cross-check | Claim + order + evidence OCR -> `raw_score`, `verified_hard_evidence_override`, findings | Deterministic heuristics + string similarity | **Operational (`PASS`)** |
| **AG-02: Graph Investigation** | `ag02_graph.py` — Detects shared devices, IPs, shipping PINs, flagged linked accounts | `customer_id` -> `linked_customers`, `flagged_linked_customers`, `graph_risk_raw_score` | NetworkX connected components (`graph/network.py`) | **Operational (`PASS`)** |
| **AG-03: Visual Evidence** | `ag03_visual.py` — Image hashes, OpenCV histogram/absdiff vs SKU baseline, cross-claim duplicates, Tesseract OCR receipt/shipping/product parsing | `evidence[]` + `enable_ocr` -> `raw_score`, `ocr_text`, `ocr_metadata`, duplicate hits | Pillow, ImageHash (`pHash`/`dHash`/`aHash`), OpenCV, Tesseract `5.5.3` | **Operational (`PASS`)** |
| **AG-04: Behavioral Analysis** | `ag04_behavioral.py` — Cohort outlier scoring, return-to-order ratio, 90-day velocity, `<3` order insufficient-history guardrail | Customer + orders/claims + `enable_isolation_forest` -> `behavioral_factor_score`, `velocity_factor_score` | Scikit-learn `IsolationForest(n_estimators=100, contamination=0.15)` (`ml/behavioral.py`) | **Operational (`PASS`)** |
| **AG-05: Risk Intelligence** | `ag05_risk.py` — Aggregates 5 factors (`25/25/25/15/10`), separates confidence & completeness, enforces 2-factor Critical cap | `AG-01`..`AG-04` + `policy` -> `RiskAssessmentOut` | Weighted non-renormalizing scorer (`risk_engine/scorer.py`) | **Operational (`PASS`)** |
| **AG-06: Policy Recommendation** | `ag06_policy.py` — Evaluates return windows, INR triggers, photo/serial requirements, 90-day frequency, escalation rules | `AG-02`, `AG-04`, `AG-05`, `policy` -> triggered rules + `recommended_action` | Configurable rule engine (`policies/engine.py`) | **Operational (`PASS`)** |
| **AG-07: Explanation Agent** | `ag07_explanation.py` — Synthesizes structured analyst explanation via **Google Gemini API** or deterministic fallback | Structured outputs of `AG-01`..`AG-06` -> `StructuredExplanationOut`, `executive_summary`, `explanation_source` | Gemini `v1beta` REST (`gemini-2.5-flash`) + Pydantic validation + deterministic fallback | **Implemented & Mock-Tested (`PASS`); Fallback Live (`PASS`); Real Gemini Key Pending `.env`** |

---

## 5. Google Gemini Integration Architecture

- **Configuration (`config.py`, `.env.example`):** Supports `LLM_PROVIDER` (`none`, `gemini`, `openai`, `openrouter`), `LLM_MODEL` (`gemini-2.5-flash`), `GEMINI_API_KEY`, `LLM_API_KEY`, and `LLM_BASE_URL`, merged safely with Admin runtime overrides in MongoDB `system_config` via `resolve_runtime_config(db)`.
- **Official REST & Structured JSON (`ag07_explanation.py`):** Calls `POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent` with `x-goog-api-key` header (never query strings), explicit `systemInstruction` anti-hallucination rules, `responseMimeType: "application/json"`, and OpenAPI 3.0 `GEMINI_RESPONSE_SCHEMA` mapped to Pydantic `StructuredExplanationOut` (`investigation_summary`, `key_findings`, `suspicious_indicators`, `supporting_evidence`, `evidence_gaps`, `risk_explanation`, `recommended_action`, `confidence_or_uncertainty`, `human_review_required`).
- **Hard Guardrails & Error Handling:** Unconditionally enforces `human_review_required = True`; never lets Gemini modify `AG-05` scores or `AG-06` rules; handles timeouts (`12s`), `401`/`403`/`404`/`429` responses, network errors, invalid JSON, empty candidates, and schema errors cleanly by returning `explanation_source="deterministic_fallback"` and scrubbing secrets via `_sanitize_error()`.
- **Frontend & PDF Reflection:** `WorkstationPage.tsx` shows `[data-testid="explanation-provider-badge"]` (`Gemini (...)` vs `Deterministic Fallback`) plus **Key Findings** and **Evidence Gaps & Uncertainty** panels; `SystemSettingsPage.tsx` shows `GEMINI_API_KEY Status` (`Not Configured` vs `Configured in local .env (hidden)`) and runtime controls; `report_service.py` embeds explanation source, risk rationale, and evidence gaps in exported PDFs.

---

## 6. Database Collections, Security & API Audit

### MongoDB Collections (`return_shield_ai` on `127.0.0.1:27017`)
16 collections active/supported: `users` (unique `email`, `user_code`, partial unique `unique_single_admin_role`), `customers`, `products`, `orders`, `return_claims`, `evidence`, `investigations`, `agent_executions`, `risk_assessments`, `fraud_relationships`, `policies`, `analyst_decisions`, `audit_logs` (unique `sequence`), `notifications`, `model_metadata`, and `system_config` (`config_id: "runtime"`).

### API Endpoints & Security Posture (49 Routes Across 17 Routers under `/api/v1`)
- **Public (`2`):** `GET /`, `GET /api/v1/system/health`, `POST /api/v1/auth/login`.
- **Authenticated (`get_current_user` + `access_status == "allowed"` + `is_active` + `token_version`):** `/auth/me`, `/auth/logout`, `/claims/*`, `/customers/*` (`GET`, `POST`, `PATCH`, `DELETE`), `/orders/*` (`GET`, `POST`, `PATCH`, `DELETE`), `/products/*` (including now-authenticated `/products/{sku}/reference-image`), `/evidence/*` (including now-authenticated `/evidence/file/{evidence_id}` via `AuthImage.tsx` Blob fetch), `/investigations/*`, `/graph`, `/analytics/*`, `/decisions/*`, `/reports/*`, `/policies` (`GET`), `/audit-logs/*`, `/simulation/*`, `/notifications/*`, `/system/settings` (`GET`).
- **Role-Restricted:** `POST /policies` (`Supervisor`/`Admin`), `POST/PATCH /users` & `PATCH /system/settings` (`admin`/`System Administrator`), `GET /users`, `GET /users/{code}`, `POST allow-access`, `POST deny-access` (`require_strict_admin`: `role == "admin"` only).
- **Hardening Verified:** Argon2id password hashing; `re.escape()` on all MongoDB `$regex` search queries (`claims.py`, `customers.py`, `audit_logs.py`); bounded `deque` rate limiter (`2048` IP cap + `60s` expiry); SHA-256 hash-chained `audit_logs` verified intact (`168+` live entries); `.env` secret scrubbed & ignored by `.gitignore`.

---

## 7. Evidence Processing, OCR & Risk Calculation

- **OCR Pipeline (`cv/evidence.py`):** Uses Tesseract `5.5.3.20260724` with OpenCV preprocessing (BICUBIC upscale, grayscale, CLAHE contrast enhancement, bilateral denoise, Laplacian unsharp blur recovery, Otsu thresholding), 0/90/180/270-degree orientation checks, bounded non-cardinal deskew (`-45, +45, -30, +30, -15, +15`) triggered when confidence `< 65%` or `< 20` alphanumeric chars, and structured parsing for Order IDs, Claim IDs, SKUs, INR totals, weights, and AWB/serial tokens.
- **Image Forensics:** SHA-256 + `pHash`/`dHash`/`aHash`, histogram correlation, quadrant diff, and cross-claim duplicate detection (`exact_sha256`, `near_duplicate_phash`). Missing EXIF scores strictly neutrally (`0`).
- **Risk Calculation (`risk_engine/scorer.py`):** Weighted 5 factors (`25/25/25/15/10`); missing data scores `0` and drops `data_completeness` without upward weight renormalization; Critical (`>=80`) requires `>=2` independent significant factors or documented courier hard-evidence override.

---

## 8. Frontend & End-to-End Investigation Workflow

- **15 Functional Screens (`frontend/src/pages/`):** `LoginPage`, `DashboardPage`, `ReturnClaimsPage`, `WorkstationPage`, `FraudNetworkPage`, `VisualEvidencePage`, `BehavioralAnalyticsPage`, `RiskIntelligencePage`, `SimulationLabPage`, `AnalystReviewPage`, `ReportsPage`, `PolicyManagementPage`, `AuditLogsPage`, `UserManagementPage` (**Employee Access Control**), `SystemSettingsPage`.
- **Bundle & UX Improvements:** All 14 protected pages code-split via `React.lazy` + `Suspense` (`index` chunk reduced from `1,280.51 kB` to `267.60 kB`, zero build warnings); fixed-header/footer scrollable sidebar (`AppShell.tsx`, `index.css`); authenticated `AuthImage.tsx` Blob component for protected images.
- **Complete 17-Step Workflow:** Executed cleanly from login -> customer -> order -> claim -> upload -> OCR/CV -> 7 agents -> risk -> graph -> explanation -> analyst decision -> MongoDB persistence -> SHA-256 audit log -> JSON & ReportLab PDF export.

---

## 9. Test Results Summary (Observed Outputs)

Full per-test tables are in `RETURN_SHIELD_AI_FINAL_TEST_RESULTS.md`:
- **Backend Pytest (`backend\.venv\Scripts\pytest.exe -v`):** **22 passed, 0 failed, 0 skipped** in `95.24s` (against `return_shield_ai_test`).
- **Frontend Vitest (`npm test`):** **7 passed, 0 failed, 0 skipped** in `47.62s` (`mocked fetch`).
- **Frontend Production Build (`npm run build`):** **PASS** (`tsc -b && vite build`, `2,072` modules, `38.42s`, zero chunk warnings).
- **Live Browser Verification (`http://localhost:5173`):** **PASS** across Login, Admin Recovery, Employee Access Control, `/workstation/CLM-2085` (authenticated `blob:` image + `Deterministic Fallback` badge + `POST /investigations/run/CLM-2085` `200 OK`), `/evidence-inspector` (`blob:` images), `/audit-logs` (`168` verified entries + new filters), and `/settings` (`GEMINI_API_KEY Status: Not Configured` + enabled Gemini/OCR/ML/RPM controls) with `0` console errors and `0` unexpected HTTP `>=400` responses.
- **Untested Externally:** Live external Google Gemini HTTP round-trip (`NOT TESTED` until user configures `GEMINI_API_KEY` in `.env`), live `429` burst saturation (`NOT TESTED`), and `docker compose up --build` (`NOT TESTED`).

---

## 10. Classification Summary & Deployment Readiness

- **Fully Working Modules (`17 / 21`):** `MOD-01`..`MOD-17` (including Customer/Order full CRUD, authenticated image routes, non-cardinal OCR deskew, Audit event filters, and full System Settings runtime persistence).
- **Partially Working Modules (`3 / 21`):** `MOD-18` Google Gemini Integration (implemented & mocked-tested; awaiting user's `.env` `GEMINI_API_KEY` for live verification), `MOD-19` Bounded Rate Limiter (`429` burst not load-tested; single-process memory), `MOD-20` Docker Compose (config updated, `NOT TESTED` on Docker daemon).
- **Incomplete / Intentionally Omitted (`1 / 21`):** `MOD-21` Public Registration & Self-Service Password Reset (excluded per specification).
- **Academic Readiness:** **Ready for Demonstration & Submission**; add your `GEMINI_API_KEY` in `.env` per `RETURN_SHIELD_AI_GEMINI_INTEGRATION_GUIDE.md` if demonstrating live external LLM narration alongside the deterministic fallback.
