# RETURN SHIELD AI — DEMONSTRATION READINESS CHECKLIST

**Verification Date:** 2026-12-24  
**Frontend URL:** `http://localhost:5173`  
**Backend API Base:** `http://127.0.0.1:8000/api/v1`  
**Database Target:** MongoDB Atlas (`return_shield_ai`)  

---

## 1. Pre-Demo Environment & Service Readiness Matrix

| Component | Verification Check | Observed Result | Status |
|---|---|---|---|
| **MongoDB Atlas** | `GET /api/v1/system/health` + PyMongo ping | `connected: true`, `db_name: "return_shield_ai"`, `34` collections, `27.13 ms` latency | **PASS** |
| **FastAPI Backend** | `uvicorn` on `127.0.0.1:8000` health probe | `HTTP 200`, `status: "healthy"`, `version: "2.14.0"` | **PASS** |
| **Vite Frontend** | Dev server on `http://localhost:5173` | `HTTP 200` served cleanly with `/api` proxy to `:8000` | **PASS** |
| **Authentication (4 Roles)** | `POST /api/v1/auth/login` verified across all 4 roles | `admin` (`HTTP 200`), `Senior Fraud Analyst` (`HTTP 200`), `Investigation Supervisor` (`HTTP 200`), `Delivery Agent` `USR-DLV-02` (`HTTP 200`) | **PASS** |
| **Gemini LLM + Fallback** | `/system/health` + `ExplanationAgent._build_deterministic_structured` | `llm_provider: "gemini"`, `llm_model: "gemini-3.5-flash-lite"`, `llm_configured: true`; offline deterministic template tested cleanly | **PASS** |
| **Tesseract OCR** | Native binary + `pytesseract.get_tesseract_version()` | `5.5.3.20260724` at `C:\Program Files\Tesseract-OCR\tesseract.EXE` | **PASS** |
| **SMTP Configuration** | Settings probe only (no outbound test mail sent) | `smtp_configured: true`, `smtp.gmail.com:587`, TLS `true`, `16`-char password normalized | **PASS** |
| **Evidence Images** | `25` Atlas `evidence` docs + `GET /api/v1/evidence/CLM-2085` + file fetch | `0` missing files on disk; authenticated `GET /evidence/file/...` returns `HTTP 200` (`156,147` bytes) | **PASS** |
| **Reports & PDF Generation** | `build_investigation_report(db, "CLM-2085")` + `generate_report_pdf()` | Valid `%PDF` binary (`5,735` bytes), `POL-v4.3` active, zero email side effects | **PASS** |
| **Enterprise RAG Chatbot** | `GET /api/v1/chatbot/health` | `HTTP 200`, `status: "ready"`, `vector_backend: "local_mongodb_hybrid"`, `9` docs, `52` chunks | **PASS** |
| **Simulation Lab** | `GET /api/v1/simulation/scenarios` + `GET /api/v1/simulation?include_archived=true` + RBAC check | `HTTP 200` (`7` scenario presets, `2` archived synthetic records); Delivery Agent blocked with `HTTP 403` | **PASS** |
| **Audit Hash Chain** | `GET /api/v1/audit-logs/verify` + archive chain verification | `verified: true` (`856` active entries at readiness check + `118` archived Atlas seed entries, `broken_sequence: null`) | **PASS** |

---

## 2. Live Demonstration Flow (Strict Read-Only / Synthetic Safe Sequence)

> **Safety Reminder for Presenters:** Do **not** alter real customer records, publish fake policy versions (`POL-v4.3` must remain active), trigger real outbound Delivery Agent emails, or initiate real refunds during evaluation. Use only `CLM-2085` / synthetic Simulation Lab scenarios for live walkthroughs.

### Role 1 — Senior Fraud Analyst (`ananya.sharma@returnshield.in` / `Analyst@1234`)
1. **Login (`/login`)**: Show split-screen UI, theme selector, and Forgot Password OTP navigation (do not submit OTP reset for live demo accounts).
   - *Expected:* JWT issued, redirected to `/dashboard`, user's persisted theme loads cleanly (`dark`).
2. **Risk Intelligence Dashboard (`/dashboard`)**:
   - *Expected:* MongoDB-backed claim metrics (`51` return claims), Recharts intake/risk distribution, and INR (`₹`) formatting.
3. **Return Claims Registry (`/claims`)**:
   - *Expected:* Search, filter, sorting, CSV export, and **Bulk Import** modal button (preview validates Excel/ZIP automatically; cancel before final confirm to keep demo dataset pristine).
4. **AI Investigation Workstation (`/workstation/CLM-2085`)**:
   - *Expected:* Displays customer (`CUST-1048`), order, `2` evidence attachments via authenticated blob loader (`AuthImage`), `AG-01`–`AG-07` outputs, Safeguards & Counter-Evidence notice, and `Explanation Agent` output badge (`Gemini` vs `Deterministic Fallback`).
5. **Fraud Network & Analytics (`/fraud-network`, `/evidence-inspector`, `/behavioral-analytics`, `/risk-intelligence`)**:
   - *Expected:* Interactive Cytoscape.js multi-account device/IP cluster graph, SHA-256 + `pHash`/`dHash` visual comparison, `IsolationForest` cohort scatter/outliers with `<3` order `insufficient_history` marker (`CUST-2410`), and withheld calibrated probability disclosure.
6. **Fraud Simulation Lab (`/simulation-lab`) — Safe Live Experimentation**:
   - *Prerequisite:* Completely isolated in `simulations` / `simulation_executions` (`is_synthetic: true`).
   - *Action:* Click **Create Simulation**, review parameters cleanly (e.g., `Empty-Box Allegation`, toggle `Include Visual Evidence`), save draft, click **Run Simulation**, inspect the **8-Section Justification Panel** and counterfactuals, and optionally toggle Dark/Light mode or archive afterwards.
7. **Global AI Chatbot (Floating Bottom-Right Widget)**:
   - *Action:* Ask *"Summarize active policy POL-v4.3 thresholds"* or *"Explain how AG-05 handles missing evidence"*.
   - *Expected:* Role-scoped grounded response citing indexed KB documents without exposing restricted admin/user data.

### Role 2 — Investigation Supervisor (`vikram.nair@returnshield.in` / `Supervisor@1234`)
8. **Supervisor Review Center (`/review-center`)**:
   - *Expected:* Demonstrates strict RBAC separation — Analysts investigate and forward, while only Supervisors see final `ACCEPT`/`REJECT` adjudication queues gated by Delivery Agent inspection feedback (`AWAITING DELIVERY AGENT FEEDBACK`).
9. **Investigation Reports (`/reports`)**:
   - *Action:* Open report for `CLM-2085` and click **Export PDF**.
   - *Expected:* Downloads valid ReportLab PDF (`~5.7 kB`); `Resend Delivery Email` button is visible exclusively to Supervisor/Admin (do not click during demo unless intentionally emailing verified test recipient).

### Role 3 — Delivery Agent (`USR-DLV-01` or `delivery.unverified@returnshield.in` / `Delivery@1234`)
10. **Delivery Inspection Portal (`/delivery-portal`)**:
    - *Expected:* Strictly isolated navigation — sidebar hides all Analyst/Admin/Simulation links (`403`/redirect guard if `/simulation-lab` or `/claims` is visited manually). Shows only assigned claims without internal fraud scores or analyst notes, plus locked one-time feedback (`409` duplicate prevention) and mandatory inspection photo enforcement.

### Role 4 — Platform Admin (`admin@returnshield.in` / `Admin@1234`)
11. **Employee Access Control (`/users`)**:
    - *Expected:* Shows `6` employees, canonical `admin` badge (`Protected` against self-deny), instant `Allow/Deny Access` (`token_version` revocation), and `Edit Email` workflow.
12. **Knowledge Base, Audit Logs & System Settings (`/knowledge-base`, `/audit-logs`, `/settings`)**:
    - *Expected:* Shows `9` indexed KB documents (`52` chunks), tamper-evident SHA-256 chain verification banner (`verified: true`), and read-only health flags (`GEMINI_API_KEY` configured/hidden, Tesseract `5.5.3`, SMTP TLS ready).
