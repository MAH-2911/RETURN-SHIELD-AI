# RETURN SHIELD AI

**Agentic E-Commerce Return Fraud Investigation & Risk Intelligence Platform**

Return Shield AI is an enterprise-grade, CPU-friendly academic investigation platform built around the workflow:

**DETECT → INVESTIGATE → EXPLAIN → PREVENT → LEARN**

It combines a FastAPI + PyMongo backend, seven coordinated specialist agents, an explainable 5-factor risk scoring engine, Scikit-learn Isolation Forest behavioral analytics, NetworkX + Cytoscape.js entity relationship graphing, OpenCV + ImageHash (+ optional Tesseract OCR) visual evidence inspection, tamper-evident SHA-256 hash-chained audit logging, ReportLab PDF dossier export, and a 15-screen React + TypeScript + Tailwind UI modeled after the Stitch design system.

---

## Core Safeguards & Design Principles
- **Human-in-the-Loop Authority:** Automated risk scores and agent findings are supporting indicators (`OBSERVED`, `INFERRED`, `HYPOTHESIS`) and never automatically prove fraud or trigger punitive action without human analyst sign-off.
- **No Missing-Data Penalty:** Missing fields (e.g., pending courier weight logs, absent EXIF metadata, or unuploaded images) are scored neutrally at `0` and never renormalize remaining weights upward.
- **Insufficient History Guardrail:** Customers with fewer than 3 historical orders are marked `insufficient_history` in behavioral analysis.
- **Critical Classification Guardrail:** Assigning `Critical` (80–100) requires at least 2 independent significant risk factors unless a documented verified hard-evidence override applies.
- **No Fabricated Calibrated Probabilities:** Heuristic weighted risk scores are kept strictly separate from calibrated fraud probabilities.

---

## Technology Stack
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Lucide React, React Router, TanStack Query, Recharts, Cytoscape.js, Vitest, React Testing Library
- **Backend:** Python, FastAPI, Pydantic v2, PyMongo, Uvicorn, PyJWT, Argon2id (`argon2-cffi`), ReportLab
- **Database:** MongoDB (15 collections with indexes and `ObjectId` references)
- **AI / ML / CV / Graph:** Scikit-learn (`IsolationForest`), Pandas, NumPy, NetworkX, OpenCV (`opencv-python-headless`), ImageHash, Pillow, PyTesseract (optional host binary with deterministic fallback)

---

## Project Structure

```
RETURN-SHIELD-AI/
├── backend/
│   ├── app/
│   │   ├── agents/        # AG-01 through AG-07 + Orchestrator
│   │   ├── api/           # FastAPI dependencies & 17 REST route modules
│   │   ├── audit/         # Tamper-evident SHA-256 hash-chained audit logger
│   │   ├── core/          # Settings, Argon2id & PyJWT security
│   │   ├── cv/            # Pillow, ImageHash, OpenCV, Tesseract adapter
│   │   ├── database/      # PyMongo manager, 15 collections & indexes
│   │   ├── graph/         # NetworkX cluster detection & Cytoscape builder
│   │   ├── ml/            # Isolation Forest & cohort behavioral metrics
│   │   ├── policies/      # Configurable return-policy rule evaluator
│   │   ├── risk_engine/   # Explainable 5-factor weighted scoring engine
│   │   ├── schemas/       # Pydantic v2 request/response models
│   │   └── services/      # Synthetic seeding, simulation lab, PDF reports
│   ├── scripts/seed_db.py
│   ├── tests/             # Pytest unit, integration & 17-step E2E tests
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/           # Fetch client with JWT Bearer support
│   │   ├── components/    # RiskBadge, StatusBadge, LoadingPanel, ErrorBanner
│   │   ├── context/       # AuthContext
│   │   ├── layouts/       # AppShell (240px sidebar, topbar, notifications)
│   │   ├── pages/         # All 15 operational screens
│   │   ├── test/          # Vitest + React Testing Library specs
│   │   ├── types/         # TypeScript API interfaces
│   │   └── utils/         # INR currency, IST date/time, styling helpers
│   ├── Dockerfile
│   └── package.json
├── data/
│   ├── catalog/           # Generated SKU studio reference baselines
│   └── uploads/           # Uploaded customer return evidence images
├── design/                # Original Google Stitch design system & 15 HTML exports
├── docs/                  # Architecture & Demo Guides
├── docker-compose.yml
├── .env.example
└── PROJECT_STATUS.md
```

---

## Installation & Startup Guide (Windows / CPU-Only)

### Prerequisites
- Python 3.11+ (tested on Python 3.14)
- Node.js 20+ & npm 10+
- MongoDB running on `mongodb://localhost:27017` (local MongoDB Community Server or Docker Compose)
- Optional: Tesseract OCR binary on PATH (falls back cleanly if unavailable)

### 1. Environment Configuration
Copy `.env.example` to `.env` in the project root and set a strong `JWT_SECRET_KEY` for non-dev environments.

### 2. Start MongoDB
Using Docker Compose (database only) or local `mongod.exe`:
```powershell
# Option A: Local mongod.exe
mongod --dbpath "$env:LOCALAPPDATA\MongoDB\data" --port 27017 --bind_ip 127.0.0.1

# Option B: Docker Compose full stack
docker compose up --build
```

### 3. Backend Setup & Startup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Seed synthetic Indian e-commerce dataset (users, products, customers, orders, claims, evidence, investigations)
python scripts\seed_db.py --force

# Start FastAPI server (Swagger UI available at http://localhost:8000/docs)
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 4. Frontend Setup & Startup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser.

---

## Default Seeded Accounts (Demo Only)
| Role | Email | Password |
|---|---|---|
| System Administrator | `admin@returnshield.in` | `Admin@1234` |
| Senior Fraud Analyst | `ananya.sharma@returnshield.in` | `Analyst@1234` |
| Investigation Supervisor | `vikram.nair@returnshield.in` | `Supervisor@1234` |
| Fraud Analyst | `rhea.kulkarni@returnshield.in` | `Analyst@1234` |

*(Public registration is disabled; System Administrators create accounts via Screen 14: User Management.)*

---

## Running Automated Tests

### Backend Tests (Pytest — uses isolated `return_shield_ai_test` DB)
```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

### Frontend Build & Tests (TypeScript + Vitest + React Testing Library)
```powershell
cd frontend
npm run build
npm test
```

---

## Known Limitations
1. **Tesseract OCR:** Requires the native Tesseract binary installed on the host OS; when absent, AG-03 and Visual Evidence Inspector report `tesseract_unavailable_fallback` without failing.
2. **LLM Narrative Adapter (AG-07):** External LLM calls are optional (`LLM_PROVIDER=none` by default) and use deterministic evidence-synthesizing templates when unconfigured.
3. **Synthetic Dataset:** All seeded records carry `is_synthetic: true`. Model evaluation benchmarks reflect synthetic holdout data, not real-world production fraud rates.
4. **Calibrated Probability:** Withheld until sufficient post-dispute verified ground-truth labels are accumulated.
