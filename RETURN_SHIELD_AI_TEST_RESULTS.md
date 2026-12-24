# RETURN SHIELD AI — TEST EXECUTION RESULTS

**Audit Date:** 2026-12-17  
**Environment:** Windows 11/10 · Python 3.14.0 (`backend/.venv`) · Node.js / Vite `v6.4.6` · MongoDB `8.0.4` (`127.0.0.1:27017`) · Tesseract OCR `5.5.3.20260724`  
**Important Rule:** Every result below reflects an actual command, script, or live browser run executed during this session. Anything not executed is explicitly marked `NOT TESTED`.

---

## 1. Automated Backend Suite (`pytest`)

- **Command Executed:** `Set-Location C:\RETURN-SHIELD-AI\backend; .\.venv\Scripts\pytest.exe -v`
- **Database Target:** Isolated `return_shield_ai_test` (dropped cleanly after session)
- **Overall Result:** **19 passed, 0 failed, 0 skipped** in `52.52s`

| Test Name | Command / Method | Expected Result | Actual Result | Status | Error / Notes |
|---|---|---|---|---|---|
| `test_missing_data_never_increases_risk_or_renormalizes` | `pytest -v` (`tests/test_agents_risk.py`) | Missing factors score 0, completeness drops, remaining weights do not renormalize upward | Passed as expected | **PASS** | None |
| `test_critical_requires_two_significant_factors_without_override` | `pytest -v` (`tests/test_agents_risk.py`) | Score >=80 with <2 significant factors & no override capped at `High` | Passed as expected | **PASS** | None |
| `test_insufficient_history_guardrail_on_cust_2410` | `pytest -v` (`tests/test_agents_risk.py`) | Customer with <3 orders flagged `insufficient_history=True`, behavioral factor `is_missing=True` | Passed as expected | **PASS** | None |
| `test_login_success_and_me` | `pytest -v` (`tests/test_auth.py`) | Valid analyst login returns JWT and `/auth/me` matches role | Passed as expected | **PASS** | None |
| `test_login_invalid_password` | `pytest -v` (`tests/test_auth.py`) | Invalid password returns HTTP `401` | Passed as expected | **PASS** | None |
| `test_no_public_registration` | `pytest -v` (`tests/test_auth.py`) | `POST /api/v1/auth/register` returns `404` or `405` | Passed as expected | **PASS** | None |
| `test_rbac_analyst_cannot_manage_users` | `pytest -v` (`tests/test_auth.py`) | Analyst calling `GET /api/v1/users` returns `403 Forbidden` | Passed as expected | **PASS** | None |
| `test_admin_can_create_and_deactivate_user` | `pytest -v` (`tests/test_auth.py`) | User creation (`201`), deactivation (`200`), blocked login (`403`) | Passed as expected | **PASS** | None |
| `test_env_admin_bootstrap_idempotent_login_and_rbac` | `pytest -v` (`tests/test_auth.py`) | Single `admin` created once via `ADMIN_*` env vars, idempotent restart, Argon2id hashed, non-admin blocked (`403`), duplicate admin blocked (`403`) | Passed as expected | **PASS** | None |
| `test_admin_employee_allow_deny_access_immediate_revocation_and_audit` | `pytest -v` (`tests/test_auth.py`) | Admin lists/inspects employees, self-deny blocked (`400`), non-admin blocked (`403`), `deny-access` immediately revokes active JWT (`403`), blocks login (`403`), preserves decisions, `allow-access` restores login while rejecting stale pre-revocation JWT (`401`), logs audit events | Passed as expected | **PASS** | None |
| `test_claims_search_filter_and_pagination` | `pytest -v` (`tests/test_claims_evidence.py`) | Search, status/risk filters, sorting, and pagination return matching claims | Passed as expected | **PASS** | None |
| `test_evidence_upload_valid_and_invalid` | `pytest -v` (`tests/test_claims_evidence.py`) | Rejects `.txt` (`400`), accepts `.png` (`201`), computes SHA-256 + pHash, detects cross-claim duplicate | Passed as expected | **PASS** | None |
| `test_mandatory_end_to_end_workflow` | `pytest -v` (`tests/test_e2e_workflow.py`) | All 17 steps: login -> customer -> order -> claim -> evidence -> 7 agents -> risk -> graph -> analyst review -> decision -> MongoDB persistence -> SHA-256 audit chain -> JSON + `%PDF` report | Passed as expected | **PASS** | None |
| `test_tesseract_binary_configured_and_version` | `pytest -v` (`tests/test_ocr_pipeline.py`) | Discovers `C:\Program Files\Tesseract-OCR\tesseract.exe` and reports version `5.5.3` | Passed as expected | **PASS** | None |
| `test_ocr_receipt_invoice_and_shipping_label_and_product` | `pytest -v` (`tests/test_ocr_pipeline.py`) | Extracts text, document types, order IDs, amounts, weights, and SKU tokens from synthetic images | Passed as expected | **PASS** | None |
| `test_ocr_handles_rotated_blurry_and_unreadable_gracefully` | `pytest -v` (`tests/test_ocr_pipeline.py`) | Handles 90-degree rotated invoice, Gaussian-blurred image, and blank image without crashing | Passed as expected | **PASS** | None |
| `test_upload_to_investigation_workflow_with_real_ocr` | `pytest -v` (`tests/test_ocr_pipeline.py`) | Uploads mismatched invoice image, OCR detects order/amount mismatch, AG-03 & AG-01 flag discrepancy and persist to MongoDB | Passed as expected | **PASS** | None |
| `test_policy_publish_and_audit_chain_verification` | `pytest -v` (`tests/test_policies_decisions_audit.py`) | Supervisor publishes policy (`201`) and `GET /api/v1/audit-logs/verify` confirms `verified: True` | Passed as expected | **PASS** | None |
| `test_analyst_cannot_publish_policy` | `pytest -v` (`tests/test_policies_decisions_audit.py`) | Fraud Analyst calling `POST /api/v1/policies` returns `403 Forbidden` | Passed as expected | **PASS** | None |

---

## 2. Frontend TypeScript Build & Vitest Suite

- **Commands Executed:** `Set-Location C:\RETURN-SHIELD-AI\frontend; npm run build` and `npm test`
- **Build Result:** **PASS** — `tsc -b && vite build` transformed `2070` modules (`dist/assets/index-CPOWAoSU.js`, `1,280.51 kB`) in `26.13s` (with Vite bundle-size advisory >500 kB, 0 TypeScript errors).
- **Vitest Result:** **6 passed, 0 failed, 0 skipped** in `27.03s` (using `vi.stubGlobal('fetch', ...)`).

| Test Name | Command / Method | Expected Result | Actual Result | Status | Error / Notes |
|---|---|---|---|---|---|
| `renders Login screen and authenticates user` | `npm test` (`src/test/App.test.tsx`) | Renders login form and posts credentials to `/auth/login` | Passed (`461ms`) | **PASS** | Mocked `fetch` |
| `displays error banner when login fails` | `npm test` (`src/test/App.test.tsx`) | Displays alert banner with `Invalid email or password.` on HTTP `401` | Passed | **PASS** | Mocked `fetch` |
| `renders Return Claims screen with search, filter, and claims table when authenticated` | `npm test` (`src/test/App.test.tsx`) | Loads `/claims` table, search input, `Create Claim` button, and hides Admin badge | Passed (`312ms`) | **PASS** | Mocked `fetch` |
| `renders Workstation with 7-agent execution details, initiate button, and analyst decision controls` | `npm test` (`src/test/App.test.tsx`) | Renders `AG-01`..`AG-07`, triggers `/investigations/run/CLM-2085`, records decision | Passed (`487ms`) | **PASS** | Mocked `fetch` |
| `displays Admin badge when authenticated user has admin role and hides it for normal users` | `npm test` (`src/test/App.test.tsx`) | Shows `Admin` badge, `sidebar-header-fixed`, scrollable `sidebar-nav-scroll` (`overflow-y-auto`, `overscroll-contain`), `sidebar-profile-footer`, `Sidebar Sign Out`, and `Employee Access Control` link | Passed | **PASS** | Mocked `fetch` |
| `allows Admin to filter employees and perform Allow/Deny Access with confirmation dialog` | `npm test` (`src/test/App.test.tsx`) | Opens `Confirm Deny Employee Access` modal, posts `deny-access` -> `Denied`, posts `allow-access` -> `Allowed`, protects Admin row | Passed | **PASS** | Mocked `fetch` |

---

## 3. Live Admin Recovery & Employee Access Control API Suite

Executed against the live FastAPI + MongoDB (`return_shield_ai`) server via Vite proxy (`http://localhost:5173/api/v1`) using `scratch/verify_admin_recovery.py`:

| Test Name | Command / Method | Expected Result | Actual Result | Status | Error / Notes |
|---|---|---|---|---|---|
| Restored Admin Login (`admin@returnshield.in`) | `POST /api/v1/auth/login` | `200 OK`, `role == "admin"`, `token_version >= 1` | `200 OK`, `role=admin`, `token_version=1` | **PASS** | None |
| Admin Session Refresh & Dashboard | `GET /api/v1/auth/me` & `GET /api/v1/analytics/dashboard` | `200 OK`, `role == "admin"`, KPI counts loaded | `200 OK`, `claims=19` | **PASS** | None |
| Admin Employee List & Details | `GET /api/v1/users` & `GET /api/v1/users/USR-RHEA-07` | `200 OK`, 4 employees returned | `200 OK`, `total=4` | **PASS** | None |
| Admin Self-Denial Safeguard | `POST /api/v1/users/USR-ADMIN-01/deny-access` | `400 Bad Request` | `400 Bad Request` | **PASS** | None |
| Non-Admin Endpoint Restriction | `GET /api/v1/users` & `POST deny-access` as `Senior Fraud Analyst` | `403 Forbidden` | `403 Forbidden` | **PASS** | None |
| Deny Access & Immediate Session Revocation | `POST /api/v1/users/USR-RHEA-07/deny-access` while holding active JWT | Active token rejected (`403`), new login blocked (`403`) | `403 Forbidden` on both | **PASS** | None |
| Allow Access & Restored Login | `POST /api/v1/users/USR-RHEA-07/allow-access` | Pre-revocation JWT rejected (`401`), fresh login succeeds (`200`) | `stale_token=401`, new login `200` | **PASS** | None |
| Audit Trail & Investigation Preservation | `GET /api/v1/audit-logs?record_ref=USR-RHEA-07` + MongoDB counts | `verified: True`, record counts unchanged | `verified: True` (`157` entries); `claims=19, investigations=20, decisions=3, evidence=5` | **PASS** | None |

---

## 4. Live Browser End-to-End Verification (Chromium Webview)

Verified via live browser subagents (`BROWSER_HOST_FACTS` confirmed `visited_origins: http://localhost:5173`, `blocked_origins: none`):

| Test Name | Command / Method | Expected Result | Actual Result | Status | Error / Notes |
|---|---|---|---|---|---|
| Restored Admin Login & Badge (`/login` -> `/dashboard`) | Browser click `"Admin"` demo button + `"Sign In to Workspace"` | `POST /auth/login` `200 OK`, `role="admin"`, `[data-testid="admin-role-badge"]` visible | Passed (`Total Return Claims: 19`, `0` console errors) | **PASS** | None |
| Employee Access Control Page (`/users`) | Sidebar click `"Employee Access Control"` | `GET /api/v1/users` `200 OK`, 4 employees shown, `Siddharth Rao` marked `Protected` | Passed (`Allowed: 4 · Denied: 0`) | **PASS** | None |
| All Remaining 12 Screens Live Navigation | Click sidebar links for `/claims`, `/workstation`, `/fraud-network`, `/evidence-inspector`, `/behavioral-analytics`, `/risk-intelligence`, `/simulation-lab`, `/review-center`, `/reports`, `/policies`, `/audit-logs`, `/settings` | Each route loads cleanly with `200` API responses, live DB data, Admin threshold editability, and hash-chain badge | All 12 routes rendered cleanly with `0` console errors and `0` authenticated API errors | **PASS** | Only 2 pre-login `GET /auth/me` `401` checks before signing in |
| Scrollable Sidebar Fixed Header & Footer | `1280x620` viewport, wheel scroll inside `[data-testid="sidebar-nav-scroll"]` | Nav shifts (`Dashboard` `y:86->5.2`, `System Settings` `y:700->619.2`), header (`y:0`) and footer (`y:665.6`) stay fixed | Passed (`0px` shift on header, footer, and `body.y` during nav scroll) | **PASS** | Executed immediately prior to final live recovery check; layout CSS unchanged since |
| Live Browser Deny/Allow Employee Flow | Filter `Rhea Kulkarni` -> `Deny Access` modal -> `Sidebar Sign Out` -> login `403` -> Admin `Allow Access` -> Rhea login `200` | `deny-access` `200`, blocked login `403`, `allow-access` `200`, restored login `200`, `Employee Access Control` hidden from Rhea | Passed end-to-end | **PASS** | Verified with temporary Admin prior to restoring `admin@returnshield.in`, then re-verified via API after restoration |

---

## 5. Untested / Excluded Areas (Explicitly Marked `NOT TESTED`)

| Area | Method | Reason Not Tested | Status |
|---|---|---|---|
| External LLM Narration (`AG-07` `_call_optional_llm`) | HTTP call to OpenAI/OpenRouter | `LLM_PROVIDER="none"` and `LLM_API_KEY=""` in environment; deterministic template fallback tested instead | **NOT TESTED** |
| Docker Compose Multi-Container Startup (`docker-compose.yml`) | `docker compose up --build` | Session verified native Windows `mongod.exe`, `uvicorn.exe`, and `vite`; Docker Compose not executed | **NOT TESTED** |
| Rate Limit `429` Saturation (`simple_rate_limit`) | >240 requests/minute burst | Middleware bypassed when `APP_ENV="test"`; burst limit not stressed against live server | **NOT TESTED** |
| Standalone Vitest Unit Specs for Remaining 10 Frontend Pages | Vitest DOM assertions | `App.test.tsx` tests 6 critical flows across 5 routes with mocked `fetch`; remaining 10 pages verified via TypeScript compile + live Chromium rendering | **NOT TESTED** *(in Vitest; verified live)* |
