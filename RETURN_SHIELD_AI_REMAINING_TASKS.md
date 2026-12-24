# RETURN SHIELD AI — REMAINING TASKS & HARDENING BACKLOG

**Audit Date:** 2026-12-17  
**Scope:** Academic MVP core workflow is functional end-to-end. Items below address partial wiring, production security hardening, and optional enhancements discovered during the source-code audit.

---

## Priority 1 — Local Configuration & Documentation Hygiene (Required Immediately)

1. **Create Local `.env` File (Manual User Action)**
   - **Location:** `C:\RETURN-SHIELD-AI\.env` or `C:\RETURN-SHIELD-AI\backend\.env` (both ignored by `.gitignore`).
   - **Action:** Copy `.env.example` and replace `JWT_SECRET_KEY` with a strong 64-character random hex secret. Because `admin@returnshield.in` (`USR-ADMIN-01`) is now restored in `return_shield_ai.users` with `role: "admin"`, `ensure_initial_admin(db)` will detect the existing admin on startup and will not duplicate it.
   - **Effort:** 5 minutes.

2. **Add `ADMIN_*` Placeholders and Proxy URL Fix in `docker-compose.yml`**
   - **Location:** [docker-compose.yml](file:///c:/RETURN-SHIELD-AI/docker-compose.yml#L16-L45)
   - **Issue:** `frontend` sets `VITE_API_BASE_URL: http://localhost:8000/api/v1` (bypassing Vite proxy) and `backend` does not pass `ADMIN_NAME`, `ADMIN_EMAIL`, or `ADMIN_PASSWORD`.
   - **Action:** Pass `ADMIN_*` env vars cleanly and test `docker compose up --build` on a Docker-enabled host.
   - **Effort:** 1 hour.

---

## Priority 2 — Functional Polish & Partial Feature Completion

3. **Align `PATCH /api/v1/system/settings` with `SystemSettingsUpdate` Schema**
   - **Locations:** [backend/app/schemas/domain.py](file:///c:/RETURN-SHIELD-AI/backend/app/schemas/domain.py#L159-L166), [backend/app/api/routes/system.py](file:///c:/RETURN-SHIELD-AI/backend/app/api/routes/system.py#L99-L125), [frontend/src/pages/SystemSettingsPage.tsx](file:///c:/RETURN-SHIELD-AI/frontend/src/pages/SystemSettingsPage.tsx)
   - **Issue:** Schema includes `llm_provider`, `llm_model`, `rate_limit_rpm`, `enable_ocr`, and `enable_isolation_forest`, but `PATCH /system/settings` only updates `high_risk_min` and `critical_risk_min` in `policies`.
   - **Fix:** Either persist runtime configuration overrides in a `system_config` MongoDB document and expose controls in `SystemSettingsPage.tsx`, or narrow `SystemSettingsUpdate` to threshold fields.
   - **Effort:** 2–3 hours.

4. **Update `AuditLogsPage.tsx` Event-Type Filter Dropdown**
   - **Location:** [frontend/src/pages/AuditLogsPage.tsx](file:///c:/RETURN-SHIELD-AI/frontend/src/pages/AuditLogsPage.tsx#L91-L100)
   - **Issue:** Dropdown lacks newer audit events (`EMPLOYEE_ACCESS_DENIED`, `EMPLOYEE_ACCESS_ALLOWED`, `ADMIN_ROLE_RESTORED`, `USER_CREATED`, `USER_UPDATED`, `USER_LOGOUT`, `SIMULATION_EXECUTED`, `SYSTEM_SETTINGS_UPDATED`, `REPORT_PDF_EXPORTED`).
   - **Fix:** Add these options (or query distinct `event_type` values from `/api/v1/audit-logs`).
   - **Effort:** 30 minutes.

5. **Add Customer & Order Update/Delete Endpoints (Optional CRUD Expansion)**
   - **Locations:** [backend/app/api/routes/customers.py](file:///c:/RETURN-SHIELD-AI/backend/app/api/routes/customers.py), [backend/app/api/routes/orders.py](file:///c:/RETURN-SHIELD-AI/backend/app/api/routes/orders.py)
   - **Issue:** Currently supports `GET` and `POST` only; editing/deleting existing customer device/IP records or orders requires direct DB updates.
   - **Effort:** 2 hours.

6. **Policy Weights & Category-Rule Inline UI Editors**
   - **Location:** [frontend/src/pages/PolicyManagementPage.tsx](file:///c:/RETURN-SHIELD-AI/frontend/src/pages/PolicyManagementPage.tsx)
   - **Issue:** Backend supports publishing custom `weights` and `category_rules` via `POST /api/v1/policies`, while the UI currently edits only the 5 threshold fields and preserves existing weights/category rules.
   - **Effort:** 2 hours.

---

## Priority 3 — Security & Production Hardening (Required Before Any Non-Demo Deployment)

7. **Authenticate Evidence & Catalog Image Endpoints**
   - **Locations:** [backend/app/api/routes/evidence.py](file:///c:/RETURN-SHIELD-AI/backend/app/api/routes/evidence.py#L148-L157), [backend/app/api/routes/products.py](file:///c:/RETURN-SHIELD-AI/backend/app/api/routes/products.py#L40-L47)
   - **Issue:** `GET /api/v1/evidence/file/{evidence_id}` and `GET /api/v1/products/{sku}/reference-image` do not require `Depends(get_current_user)` because `<img>` elements do not attach `Authorization: Bearer` headers.
   - **Fix:** Issue short-lived signed image tokens, `HttpOnly` auth cookies, or fetch images via authenticated `Blob` URLs (`apiDownloadBlob`) in `WorkstationPage.tsx` and `VisualEvidencePage.tsx`.
   - **Effort:** 2 hours.

8. **Remove Demo Credential Pre-Fills & Quick-Switch Buttons for Production**
   - **Location:** [frontend/src/pages/LoginPage.tsx](file:///c:/RETURN-SHIELD-AI/frontend/src/pages/LoginPage.tsx#L10-L170)
   - **Issue:** `LoginPage.tsx` pre-fills analyst credentials and exposes one-click demo credential buttons (`Admin`, `Senior Analyst`, `Supervisor`) for academic demonstration.
   - **Fix:** Gate quick-login helpers behind `import.meta.env.DEV && import.meta.env.VITE_ENABLE_DEMO_ACCOUNTS === 'true'`.
   - **Effort:** 30 minutes.

9. **Replace In-Memory Rate Limiter with Bounded TTL / Redis Store**
   - **Location:** [backend/app/main.py](file:///c:/RETURN-SHIELD-AI/backend/app/main.py#L66-L76)
   - **Issue:** `_rate_buckets` grows per unique client IP without key cleanup and does not share state across multiple Uvicorn workers.
   - **Effort:** 2 hours.

10. **Enforce Separate Legacy `System Administrator` vs Designated `admin` Role Policy**
    - **Locations:** [backend/app/api/deps.py](file:///c:/RETURN-SHIELD-AI/backend/app/api/deps.py#L55-L57), [backend/app/services/seed_service.py](file:///c:/RETURN-SHIELD-AI/backend/app/services/seed_service.py#L59-L67)
    - **Note:** Employee Access Control (`GET /users`, `allow-access`, `deny-access`) strictly enforces `role == "admin"`, whereas `POST /users` and `PATCH /users/{user_code}` currently allow `("admin", "System Administrator")` to preserve existing `test_auth.py` behavior (`admin@returnshield.in` seeded as `System Administrator` in test fixtures). Once test fixtures migrate fully to `"admin"`, consolidate `require_admin` to `"admin"`.
    - **Effort:** 1 hour.

---

## Priority 4 — QA, ML Calibration & External Integration

11. **Expand Frontend Vitest Coverage & Reduce Main Bundle Chunk Size**
    - Add dedicated Vitest specs for the remaining 10 pages (`FraudNetworkPage`, `VisualEvidencePage`, `BehavioralAnalyticsPage`, `RiskIntelligencePage`, `SimulationLabPage`, `AnalystReviewPage`, `ReportsPage`, `PolicyManagementPage`, `AuditLogsPage`, `SystemSettingsPage`, plus deeper `DashboardPage` chart assertions) and split Recharts/Cytoscape via `React.lazy()` to resolve Vite's `>500 kB` chunk warning.
    - **Effort:** 4–6 hours.

12. **Live External LLM Verification (`AG-07`) & Ground-Truth Probability Calibration**
    - Test `ag07_explanation.py` against a live OpenAI/OpenRouter endpoint when an API key is supplied, and collect real post-dispute outcomes before enabling calibrated fraud probability (`calibrated_probability_available=True`).
    - **Effort:** 2 hours (LLM verification); ongoing post-deployment (ML calibration).
