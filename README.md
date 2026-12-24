# RETURN SHIELD AI

**Agentic E-Commerce Return Fraud Investigation & Risk Intelligence Platform**

Return Shield AI is a CPU-friendly academic investigation platform built around the workflow:

**DETECT → INVESTIGATE → EXPLAIN → PREVENT → LEARN**

It combines a FastAPI + PyMongo backend, MongoDB Atlas (and local MongoDB compatibility), seven coordinated specialist agents, an explainable 5-factor risk scoring engine, Scikit-learn Isolation Forest behavioral analytics, NetworkX + Cytoscape.js entity relationship graphing, OpenCV + ImageHash + Tesseract OCR visual evidence inspection, an isolated Fraud Simulation Lab with 8-section structured justification, enterprise RAG Chatbot + Knowledge Base, Bulk Excel/ZIP claim ingestion, strict multi-role workflows (`admin`, `Senior Fraud Analyst`/`Fraud Analyst`, `Investigation Supervisor`, `Delivery Agent`), ReportLab PDF dossier export, and a responsive React + TypeScript + Tailwind UI with employee-isolated Dark/Light themes.

---

## Core Safeguards & Design Principles
- **Human-in-the-Loop & Strict RBAC:** Automated risk scores and AI findings (`OBSERVED`, `INFERRED`, `HYPOTHESIS`) are decision-support signals only. Analysts investigate and forward completed dossiers to the Supervisor; Delivery Agents submit independent inspection evidence/feedback only on assigned claims; Supervisors issue final `ACCEPT`/`REJECT` adjudications.
- **No Missing-Data Penalty:** Missing fields (pending courier weights, absent EXIF metadata, or disabled visual checks) score neutrally at `0` without upward weight renormalization.
- **Insufficient History Guardrail:** Customers with `<3` historical orders are marked `insufficient_history` in behavioral scoring.
- **Critical Classification Guardrail:** Assigning `Critical` (`80–100`) requires at least `2` independent significant factors unless a documented courier hard-evidence override applies.
- **No Fabricated Calibrated Probabilities:** Heuristic weighted risk scores remain strictly separate from calibrated fraud probabilities (`calibrated_probability_available=False`).
- **Simulation Isolation:** Saved Simulation Lab scenarios and runs execute in dedicated `simulations` / `simulation_executions` collections (`is_synthetic=true`) and never modify operational claims, customers, orders, refunds, or outbound customer/agent emails.

---

## User Roles & Permissions
| Role | Capabilities & Restrictions |
|---|---|
| **`admin` (Designated Admin)** | Single-admin RBAC via `unique_single_admin_role`; manages Employee Access Control (allow/deny + immediate JWT revocation via `token_version`, email editing + verification), Knowledge Base documents/indexing, System Settings, Audit Logs, and Simulation Lab. Cannot make Supervisor claim decisions. |
| **Senior Fraud Analyst / Fraud Analyst** | Creates customers/orders/claims and Bulk Excel/ZIP imports; uploads/inspects visual evidence; runs `AG-01`–`AG-07`; reviews risk/graph/behavioral analytics & reports; creates/runs/archives own simulations; forwards completed cases to Supervisor. Cannot issue final `ACCEPT`/`REJECT` decisions or resend delivery-agent emails. |
| **Investigation Supervisor** | Reviews forwarded investigation dossiers and Delivery Agent operational feedback in Supervisor Review Center; issues final `ACCEPT`/`REJECT` decisions, requests further investigation/delivery info, publishes policies (`POL-v4.x`), and resends delivery-agent PDF emails cleanly. |
| **Delivery Agent** | Restricted exclusively to `/delivery-portal`; views only claims assigned to their account (sanitized operational fields without internal fraud scores or analyst notes); submits mandatory inspection photo + locked one-time feedback (`409` duplicate prevention). Blocked (`403`/redirected) from internal investigation, admin, and simulation routes. |

---

## Seven-Agent Architecture (`AG-01` – `AG-07`)
1. **AG-01 Claim Analysis:** Order/refund consistency, outbound vs. inbound courier weight delta, prior return-reason similarity, and OCR cross-checks.
2. **AG-02 Graph Investigation:** NetworkX connected-component discovery across shared devices, IPs, addresses, and flagged accounts.
3. **AG-03 Visual Evidence:** Pillow validation, SHA-256 + `pHash`/`dHash`/`aHash`, OpenCV comparison against SKU reference baselines, cross-claim duplicate matching, and Tesseract OCR (`0°/90°/180°/270°` cardinal recovery + bounded non-cardinal deskew + structured field parsing).
4. **AG-04 Behavioral Analysis:** Scikit-learn `IsolationForest` outlier detection, 90-day claim velocity, and `<3` order insufficient-history guardrail.
5. **AG-05 Risk Intelligence:** Deterministic 5-factor policy-weighted scorer (`25/25/25/15/10`) with confidence/completeness separation and Critical guardrails.
6. **AG-06 Policy Recommendation:** Configurable MongoDB `policies` evaluator (currently `POL-v4.3` active) returning triggered conditions and operational recommendations.
7. **AG-07 Explanation Agent:** Google Gemini `v1beta` REST (`gemini-3.5-flash-lite`) structured JSON synthesis (`StructuredExplanationOut`) with strict deterministic template fallback and locked authoritative risk/policy outputs.

---

## Fraud Simulation Lab (`/simulation-lab`)
- **Saved Simulation Lifecycle:** Create simulations without immediate execution (`draft`), review configuration before saving, edit parameters (creator/Admin), execute with atomic `409` concurrency protection, inspect stored execution history without re-invoking Gemini, soft-delete/archive (with active-run protection), and restore archived simulations.
- **8-Section Justification Panel:** Executive Summary, Risk Score Justification, Agent-by-Agent Breakdown (`AG-01`–`AG-07`, explicitly showing `Not executed` when visual evidence is excluded), 6-category Evidence & Indicators classification, Policy Conditions Matrix (`POL-v4.3`), Isolated Engine Counterfactuals, Limitations & Confidence, and Experimental Disclaimer with explicit `Gemini AI` vs. `Deterministic Fallback Template` source labelling.

---

## Technology Stack
- **Frontend:** React `18`, TypeScript, Vite `6.4`, Tailwind CSS, Lucide React, React Router `7`, TanStack Query `5`, React Hook Form, Zod, Recharts, Cytoscape.js, Vitest, React Testing Library
- **Backend:** Python `3.14` (`3.11+` supported), FastAPI, Pydantic v2, PyMongo (`pymongo[srv]` + `dnspython`), Uvicorn, PyJWT (`HS256`), Argon2id (`argon2-cffi`), HTTPX, ReportLab, OpenPyXL
- **AI / ML / CV / Graph:** Google Gemini `v1beta` REST (`gemini-3.5-flash-lite` + `gemini-embedding-001`), Scikit-learn (`IsolationForest`), Pandas, NumPy, NetworkX, OpenCV (`opencv-python-headless`), ImageHash, Pillow, PyTesseract (`Tesseract OCR 5.5.3`)
- **Database:** MongoDB Atlas (`mongodb+srv://...` primary database `return_shield_ai`, isolated test DB `return_shield_ai_test`, compatible with local MongoDB `8.x`)

---

## Environment Variables (Placeholders Only)
Copy `.env.example` to `.env` in the repository root and configure your own secrets (`.env` is gitignored — never commit real keys, passwords, or connection URIs):

```env
APP_ENV=development
MONGODB_URI=mongodb+srv://<db_username>:<url_encoded_db_password>@<cluster_host>/?appName=Cluster0
DATABASE_NAME=return_shield_ai
MONGODB_TEST_DB_NAME=return_shield_ai_test
JWT_SECRET_KEY=<YOUR_64_CHAR_RANDOM_HEX_SECRET>
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=<YOUR_GEMINI_API_KEY>
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=<YOUR_SMTP_EMAIL>
SMTP_PASSWORD=<YOUR_16_CHAR_APP_PASSWORD>
SMTP_FROM_EMAIL=<YOUR_SMTP_EMAIL>
SMTP_FROM_NAME=RETURN SHIELD AI
SMTP_USE_TLS=true
ADMIN_NAME=Siddharth Rao
ADMIN_EMAIL=admin@returnshield.in
ADMIN_PASSWORD=<YOUR_ADMIN_PASSWORD>
```

---

## Setup & Startup Commands

### Backend (FastAPI + Uvicorn)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --app-dir C:\RETURN-SHIELD-AI\backend --host 127.0.0.1 --port 8000
```
*(Optional on a blank database: run `python scripts\seed_db.py` cleanly before starting.)*

### Frontend (React + Vite)
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

---

## Testing Commands
```powershell
# Backend Pytest Suite (runs against isolated return_shield_ai_test DB)
Set-Location C:\RETURN-SHIELD-AI\backend
.\.venv\Scripts\pytest.exe -v

# Frontend Vitest + TypeScript + Production Vite Build
Set-Location C:\RETURN-SHIELD-AI\frontend
npm test
npm run build
```

---

## Security Considerations & Known Limitations
- **Secret Handling:** Passwords use Argon2id (`argon2-cffi`); JWT tokens validate `token_version`, `is_active`, and `access_status`; all `$regex` inputs escape user strings; media routes require Bearer auth; errors scrub API keys and MongoDB URIs.
- **Evidence Files Storage:** Uploaded evidence images (`data/uploads/`) are stored on the local filesystem rather than cloud object storage (`S3`/`GCS`).
- **Chatbot Vector Retrieval:** Uses `local_mongodb_hybrid` retrieval across indexed chunks (`52` chunks) rather than an Atlas Vector Search index (`atlas_vector_search: false`).
- **SMTP Outbound Delivery:** SMTP configuration and TLS/App-Password health are verified, while external recipient inbox delivery is not continuously asserted in automated tests (mocked in CI tests to avoid sending real mail).
- **Calibrated Risk Probabilities:** Withheld (`calibrated_probability_available=False`) until verified post-dispute ground-truth outcomes accumulate.
- **Academic Scope:** Rated for single-node FastAPI deployment (`deque` rate limiter in memory) and synthetic/academic datasets; not hardened for clustered multi-tenant production.
