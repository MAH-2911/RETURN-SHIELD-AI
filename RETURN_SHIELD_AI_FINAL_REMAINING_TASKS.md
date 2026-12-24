# RETURN SHIELD AI — FINAL REMAINING TASKS & MANUAL SETUP

**Audit Date:** 2026-12-17  
**Overall Academic Project Status:** Core platform, 15 UI screens, 7 agents, Gemini API integration + fallback, Admin recovery, Employee Access Control, authenticated media, non-cardinal OCR deskew, full Pytest (`22/22`), Vitest (`7/7`), and production code-split build (`2,072` modules) are **implemented and verified**.

---

## 1. Mandatory User Manual Actions

1. **Configure Local `.env` for Google Gemini & Strong JWT Secret**
   - Create `C:\RETURN-SHIELD-AI\.env` (copy from [.env.example](file:///c:/RETURN-SHIELD-AI/.env.example)) — `.env` is excluded by `.gitignore`.
   - Generate a key at `https://aistudio.google.com/apikey` and populate:
     ```env
     JWT_SECRET_KEY="YOUR_64_CHAR_RANDOM_HEX_SECRET"
     LLM_PROVIDER="gemini"
     LLM_MODEL="gemini-2.5-flash"
     GEMINI_API_KEY="YOUR_REAL_GEMINI_API_KEY"
     ```
   - Restart the FastAPI backend so `Settings` loads `.env`.
2. **Execute Live Gemini Verification (`PHASE 8`)**
   - Confirm `/api/v1/system/health` reports `"llm_provider": "gemini"` and `"gemini_api_key_configured": true`.
   - Run **Re-Run 7-Agent Investigation** on `/workstation/CLM-2085` and confirm the badge switches from **Deterministic Fallback** to **Gemini (`gemini-2.5-flash`)** cleanly.

---

## 2. Optional Future & Production Hardening Tasks

1. **Test Containerized Deployment (`docker-compose.yml`):** Run `docker compose up --build` on a Docker Desktop/Linux host to verify end-to-end container networking (`docker-compose.yml` is updated with `VITE_API_BASE_URL=/api/v1` and `ADMIN_*` / `GEMINI_API_KEY` env passthroughs, but not executed in this native Windows session).
2. **Expose Customer/Order Edit & Policy Weight UI Forms:** Backend now supports full Customer & Order `GET`/`POST`/`PATCH`/`DELETE` (`customers.py`, `orders.py`) and Policy `weights`/`category_rules` (`policies.py`), while UI currently provides creation modals for Customers/Orders (`ReturnClaimsPage.tsx`) and threshold controls for Policies (`PolicyManagementPage.tsx`).
3. **Production-Grade Distributed Rate Limiter:** `main.py` now bounds and prunes `_rate_buckets` in memory; replace with Redis if deploying multiple Uvicorn worker processes.
4. **Gate Demo Quick-Fill Credentials & Calibrate ML Probabilities:** Gate `LoginPage.tsx` quick-fill buttons behind `import.meta.env.DEV`, expand Vitest page coverage beyond the 7 core flows, and collect real post-dispute outcomes before calibrating probability estimates.
