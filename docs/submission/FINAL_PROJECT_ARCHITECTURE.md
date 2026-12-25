# RETURN SHIELD AI — FINAL PROJECT ARCHITECTURE

**Version:** `2.14.0`  
**Verified Baseline Commit:** `dfe1d11522ce5fb4875bec591d10ca53d2665f82`  
**Workflow Model:** `DETECT → INVESTIGATE → EXPLAIN → PREVENT → LEARN`  

---

## 1. System Overview & Architectural Principles

Return Shield AI is a decoupled three-tier web platform for **decision-support** in e-commerce return fraud triage. Every design boundary enforces four safeguards:

1. **Human-in-the-Loop Governance:** AI outputs (`AG-01`–`AG-07`), composite risk scores, and `POL-v4.3` rules never approve or deny refunds autonomously.
2. **Missing-Data Neutrality (`risk_engine/scorer.py`):** Missing inputs (pending courier weights, absent photographs, or `<3` historical customer orders) score strictly at `0` without upward weight renormalization; only `data_completeness` decreases.
3. **Calibrated Probability Restraint:** Composite scores (`0–100`) are labeled explicitly as heuristic weighted signals (`calibrated_probability_available=False`) until empirical post-dispute outcomes exist.
4. **Role Isolation & Auditability:** Strict separation of duties across `admin`, `Senior Fraud Analyst`/`Fraud Analyst`, `Investigation Supervisor`, and `Delivery Agent`, backed by SHA-256 hash-chained `audit_logs`.

---

## 2. Three-Tier Technology Stack

| Layer | Technologies & Libraries | Responsibility |
|---|---|---|
| **Presentation (`frontend/`)** | React `18.3`, TypeScript `5.7`, Vite `6.4`, Tailwind CSS `3.4`, React Router `7.1`, TanStack Query `5.64`, Recharts `2.15`, Cytoscape.js `3.30`, Lucide Icons | `15` core domain screens + Auth (`Login`, `Forgot Password`, `Verify Email`) + Delivery Portal + KB UI; employee-isolated Dark/Light theme (`ThemeContext`); responsive mobile/desktop TopBar (`AppShell.tsx`); authenticated `AuthImage` blob fetcher; SSE realtime event subscriber (`useRealtimeSync.ts`). |
| **API & Agentic Core (`backend/`)** | Python `3.14`, FastAPI `0.115.6`, Pydantic v2, PyJWT (`HS256`), Argon2id (`argon2-cffi`), Uvicorn, ReportLab `4.3.1`, OpenPyXL `3.1.5`, HTTPX `0.28.1` | `21` FastAPI route modules mounted under `/api/v1`; bounded IP `deque` rate limiter; JWT `token_version` revocation; workflow state machine (`core/workflow.py`); PDF generation; Gmail SMTP STARTTLS delivery; bulk Excel/ZIP parser (`bulk_import_service.py`, `bulk_zip_package.py`). |
| **AI / ML / CV / Graph** | Scikit-learn (`IsolationForest`), NetworkX `3.6.1`, OpenCV `4.11` (`headless`), ImageHash `4.3.2`, Pillow `12+`, PyTesseract (`Tesseract 5.5.3`), Google Gemini `v1beta` REST (`gemini-3.5-flash-lite`, `gemini-embedding-001`) | Multi-agent investigation pipeline (`AG-01`–`AG-07`), optical receipt/shipping label OCR with cardinal/non-cardinal deskew, fraud ring clustering, hybrid RAG chatbot (`chatbot/`), and isolated Simulation Lab (`simulation_service.py`). |
| **Persistence (`MongoDB Atlas`)** | `pymongo[srv]==4.16.0` on `return_shield_ai` (`34` collections) | Operational domain records, policy versions, agent execution logs, SHA-256 active audit chain + pre-seed archive, RAG chunks, and isolated synthetic simulation records (`simulations`, `simulation_executions`). |

---

## 3. Seven-Agent Orchestration Pipeline (`backend/app/agents/`)

`orchestrator.py` (`run_full_investigation`) loads the claim, customer, order, product, active policy (`POL-v4.3`), and runtime configuration (`resolve_runtime_config(db)`), then executes `AG-01` through `AG-07` sequentially over a shared `context` dictionary. Each specialist inherits `BaseSpecialistAgent` (`base.py`), records latency and tool provenance, and tags outputs as `OBSERVED`, `INFERRED`, or `HYPOTHESIS`.

```
[Claim + Order + Customer + Product + Evidence + Active Policy]
        │
        ├──> AG-01 Claim Analysis      (Value parity, courier weight delta, text similarity)
        ├──> AG-02 Graph Investigation (NetworkX device/IP/address clusters -> linked flagged accounts)
        ├──> AG-03 Visual Evidence     (Pillow check, SHA-256, pHash/dHash/aHash, OpenCV diff, Tesseract OCR)
        ├──> AG-04 Behavioral Analysis (Scikit-learn IsolationForest, 90d velocity, <3 order guardrail)
        │
        ▼
[AG-05 Risk Intelligence]  ── Weighted 5-factor formula (25/25/25/15/10), 2-factor Critical cap
        │
        ▼
[AG-06 Policy Recommendation] ── Evaluates POL-v4.3 rules (POL-WINDOW-01 .. POL-ESC-06)
        │
        ▼
[AG-07 Explanation Agent]  ── Gemini v1beta structured JSON schema (temp 0.15) OR deterministic fallback
```

### Weight & Guardrail Model (`AG-05` + `AG-06`)
- **Weights:** Behavioral Anomalies (`25%`), Graph Relationship Risk (`25%`), Visual Evidence Mismatch (`25%`), Return Frequency & Velocity (`15%`), Claim & Order Inconsistencies (`10%`).
- **Critical Band Rule (`score >= 80`):** Requires at least `2` independent significant factors (`raw_score >= 55.0`) or a documented courier weight + manifest hard-evidence override (`verified_hard_evidence_override`); otherwise capped at `High`.

---

## 4. Database Architecture (`34` Collections in MongoDB Atlas)

- **Identity & Access:** `users` (unique `email`, `user_code`, partial unique index `unique_single_admin_role` on `role: "admin"`, `token_version`, `preferences.theme`), `email_verification_tokens`, `password_reset_otps` (HMAC-SHA256 OTP hashes).
- **Commerce & Claims:** `customers`, `products`, `orders`, `return_claims` (canonical SHA-256 duplicate fingerprint index), `evidence`, `claim_imports`, `claim_import_previews`, `claim_duplicate_reports`.
- **Agentic Workflow & Governance:** `investigations`, `agent_executions`, `risk_assessments`, `fraud_relationships`, `policies` (`POL-v4.1`, `POL-v4.2`, active `POL-v4.3`), `analyst_decisions`, `delivery_feedback` (unique active constraint preventing duplicate submissions), `supervisor_decisions`, `assignment_history`, `reports`, `email_deliveries`, `notifications`, `model_metadata`, `system_config`.
- **Audit & Compliance:** `audit_logs` (active SHA-256 hash chain, `sequence` unique) and `audit_logs_atlas_seed_archive` (preserved pre-migration Atlas seed chain).
- **RAG Chatbot & Simulation Lab:** `chatbot_knowledge_documents`, `chatbot_document_chunks` (`$text` index + persisted vector embeddings), `chatbot_ingestion_jobs`, `chatbot_conversations`, `chatbot_messages`, `chatbot_feedback`, `simulations` (`is_synthetic: true`), `simulation_executions`.

---

## 5. Security, RBAC & Data Flow Controls

- **Password Policy & Hashing:** `^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,}$` (`MAX 128`) hashed with Argon2id (`time_cost=2, memory_cost=65536, parallelism=2`).
- **Session Revocation:** Every request passing `get_current_user` (`api/deps.py`) verifies `access_status != "denied"`, `is_active == True`, and `token_version` parity against live MongoDB user state.
- **Media Authentication:** `/evidence/file/{evidence_id}` and `/products/{sku}/reference-image` require valid Bearer JWTs and are rendered in the UI via `AuthImage.tsx` using authenticated `fetch` + `URL.createObjectURL`.
- **NoSQL Injection Prevention:** Search endpoints escape user query inputs with `re.escape()` prior to constructing MongoDB `$regex` filters, and chatbot secret filters strip accidental API keys/URIs.
