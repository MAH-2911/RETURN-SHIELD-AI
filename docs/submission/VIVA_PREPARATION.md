# RETURN SHIELD AI — VIVA VOCE PREPARATION GUIDE

> **Academic Integrity Statement:** Every technical claim below describes the actual verified implementation in `C:\RETURN-SHIELD-AI` (`dfe1d11522ce5fb4875bec591d10ca53d2665f82`). No production fraud-detection precision/recall metrics are claimed because live labeled dispute ground truth is outside the scope of this synthetic/academic dataset.

---

## 1. Problem Statement
E-commerce platforms experience high-cost return abuse such as empty-box returns, counterfeit/used item swaps, policy-window abuse, and coordinated multi-account fraud rings. Manual investigation across disconnected order tables, courier manifests, customer history, and images is slow and error-prone, whereas black-box automated blocks risk falsely accusing legitimate customers when evidence is simply incomplete.

## 2. Proposed Solution
**Return Shield AI** implements a structured, CPU-friendly, multi-agent triage and investigation platform following **DETECT → INVESTIGATE → EXPLAIN → PREVENT → LEARN**. It combines deterministic heuristics, NetworkX graph clustering, Scikit-learn `IsolationForest`, OpenCV + ImageHash + Tesseract OCR forensics, a configurable policy engine, Google Gemini structured narratives with deterministic fallback, and strict 3-role human-in-the-loop governance before any refund decision occurs.

---

## 3. Core Architecture Q&A (All 21 Viva Topics)

### Q1. How do the Seven Specialist Agents (`AG-01`–`AG-07`) work and how are they orchestrated?
- **Orchestrator (`backend/app/agents/orchestrator.py`):** Coordinates `AG-01` through `AG-07` sequentially over a shared `context` dictionary (`claim`, `customer`, `order`, `product`, `policy`, `runtime_config`, `upstream_outputs`, `all_findings`). Each agent inherits `BaseSpecialistAgent`, logs execution latency and tool names into `agent_executions`, and degrades gracefully without crashing the pipeline.
- **AG-01 Claim Analysis (`ag01_claim.py`):** Compares requested INR refund against order value, checks inbound vs outbound courier weight deltas (`>= 55%` triggers empty-box hard-evidence flag), compares claim text similarity (`SequenceMatcher`) against customer history, and cross-checks OCR order tokens.
- **AG-02 Graph Investigation (`ag02_graph.py`):** Queries `fraud_relationships` and connected components via `NetworkX` (`graph/network.py`) across customer IDs, devices, normalized IPs, and hashed shipping addresses+PINs to surface linked flagged accounts.
- **AG-03 Visual Evidence (`ag03_visual.py`):** Validates image structure, computes cryptographic and perceptual hashes, compares against catalog SKU baselines, detects cross-claim reused photos, and executes Tesseract OCR.
- **AG-04 Behavioral Analysis (`ag04_behavioral.py`):** Profiles return-to-order ratios, 90-day velocity, refund latency, and Scikit-learn `IsolationForest` outlier scores with an insufficient-history guardrail.
- **AG-05 Risk Intelligence (`ag05_risk.py`):** Aggregates the five weighted risk factors deterministically and applies missing-data neutrality and Critical classification safeguards.
- **AG-06 Policy Recommendation (`ag06_policy.py`):** Evaluates active MongoDB policy thresholds (`POL-v4.3`) to produce concrete rule codes (`POL-WINDOW-01` through `POL-ESC-06`) and recommended next actions.
- **AG-07 Explanation Agent (`ag07_explanation.py`):** Calls Google Gemini `v1beta` REST with an explicit OpenAPI `responseSchema` mapped to `StructuredExplanationOut`, or falls back seamlessly to a deterministic structured template.

### Q2. Why React Frontend + FastAPI Backend + MongoDB Atlas?
- **React 18 + TypeScript + Vite (`frontend/`):** Component modularity, route-level `React.lazy` code splitting (`15` core screens + Auth + Delivery Portal + KB), strict static typing, `Cytoscape.js` interactive graph canvases, `Recharts` visual charts, and employee-isolated Light/Dark CSS variable theming.
- **FastAPI (`backend/`):** Async-ready Python REST framework with Pydantic v2 schema validation, native OpenAPI docs, seamless integration with Python CV/ML libraries (`OpenCV`, `scikit-learn`, `pytesseract`, `NetworkX`, `ReportLab`), and sub-50ms health probes.
- **MongoDB Atlas (`return_shield_ai`):** Document flexibility fits heterogeneous agent execution traces, OCR metadata JSON, policy rules, and chatbot document chunks cleanly, while unique/partial indexes enforce RBAC (`unique_single_admin_role`), deduplication (`canonical_claim_fingerprint`), and feedback locks.

### Q3. How are Authentication, RBAC, and the 3-Role Workflow enforced?
- **Security:** Argon2id password hashing (`argon2-cffi`), strict complexity regex, HS256 JWT tokens, email-OTP password reset (`HMAC-SHA256` hashed 6-digit OTPs), and live `token_version` checks in `api/deps.py` for instant session revocation when an Admin clicks **Deny Access**.
- **Single Admin Constraint:** Enforced via a MongoDB partial unique index (`unique_single_admin_role` on `role == "admin"`). Admin manages user access, emails, KB ingestion, audit verification, and system settings—without deciding claims.
- **Workflow Separation of Duties:**
  1. Claim created (`NEW`) -> random eligible verified Delivery Agent automatically assigned.
  2. **Analyst** investigates (`AG-01`–`AG-07`), uploads evidence, adds notes, and forwards to Supervisor (`READY` / `AWAITING_DELIVERY_AGENT_FEEDBACK`). Analysts are blocked (`403`) from issuing final decisions or emailing Delivery Agents.
  3. **Delivery Agent** is confined strictly to `/delivery-portal` (sanitized fields without fraud scores), must attach inspection imagery, and can submit final feedback only once (`HTTP 409 Conflict` enforced via unique active DB index unless Supervisor reopens).
  4. **Investigation Supervisor** reviews both the Analyst dossier and Delivery Agent feedback (gated until feedback arrives), then records the final `ACCEPT` or `REJECT` verdict.

### Q4. How do Evidence Processing and Tesseract OCR (`5.5.3`) handle poor images?
- **`validate_and_inspect_image_bytes` (`backend/app/cv/evidence.py`):** Verifies binary image headers and dimensions (`8px`–`10000px`, `<= 40M` pixels, `<= 10 MB`) with Pillow rather than trusting filenames or MIME headers.
- **Image Forensics:** Generates `SHA-256` (exact duplicate detection across claims), perceptual hashes (`pHash`, `dHash`, `aHash` via `ImageHash`), and OpenCV histogram correlation + spatial diff against SKU reference baselines. Missing EXIF never adds penalty.
- **OCR Orientation & Deskew Pipeline:** Applies BICUBIC upscaling, grayscale conversion, CLAHE contrast enhancement, bilateral denoising, Laplacian unsharp sharpening, and Otsu thresholding. Commit `5478f63` ensured `90°/180°/270°` cardinal rotation evaluation runs whenever `0°` OCR produces `< 24` alphanumeric characters or `< 65.0` mean confidence, followed by bounded non-cardinal deskew (`±15°, ±30°, ±45°`), and regex extraction of Order IDs, Claim IDs, SKUs, INR totals, weights, and AWB tokens.

### Q5. How do the Fraud Network, Risk Intelligence, and Policy Engine prevent false accusations?
- **Fraud Network (`graph/network.py`):** Links customers to shared device IDs, normalized IPs, and SHA-1 hashed shipping address+PIN nodes, explicitly warning investigators that shared IPs/addresses may reflect legitimate households (`confidence: 0.68`).
- **Behavioral Analysis (`ml/behavioral.py`):** Trains `IsolationForest` on customer cohort features (`total_orders`, `return_to_order_ratio`, `claims_90d`, `high_value_skew`, `avg_latency_days`), but **bypasses outlier penalty cleanly** (`insufficient_history=True`, raw score `0`) whenever `total_orders < 3` (e.g., `CUST-2410`).
- **Risk Engine (`risk_engine/scorer.py`):** Computes weighted contributions (`25/25/25/15/10`) without upward weight renormalization when a factor is missing, tracks `data_completeness` separately, and enforces the Critical classification cap (`>= 80` requires `>= 2` independent significant factors `>= 55` unless verified courier weight hard-evidence override applies).
- **Policy Engine (`policies/engine.py`):** Evaluates versioned policies stored in MongoDB (`POL-v4.3` active) cleanly separated from hardcoded scoring constants.

### Q6. How are Google Gemini and the Deterministic Fallback integrated safely?
- **`AG-07` (`ag07_explanation.py`) & Chatbot (`chatbot/llm.py`):** Send `x-goog-api-key` in HTTP headers (never query URLs), invoke `generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent` with `responseMimeType: "application/json"` and `GEMINI_RESPONSE_SCHEMA`, scrub keys from any error strings (`_sanitize_error`), and **lock** authoritative `AG-05` scores, `AG-06` recommendations, and `human_review_required=True` server-side so the LLM cannot hallucinate or override decisions.
- **Fallback:** Whenever the key is absent, rate-limited (`429`), timed out (`12s`), unavailable (`503`/`404`), or malformed, `_build_deterministic_structured` produces a clinical structured explanation cleanly and labels it `Deterministic Fallback Template` in the UI and PDF exports.

### Q7. How do the Enterprise RAG Chatbot, Fraud Simulation Lab, Bulk Import, and Audit Logs work?
- **RAG Chatbot (`backend/app/chatbot/`):** Admin-managed ingestion (`KnowledgeBasePage`) chunks documents (`900` chars / `160` overlap), computes `gemini-embedding-001` (`768`-dim) or local fallback vectors, stores chunks in `chatbot_document_chunks`, retrieves via RBAC-filtered (`allowed_roles`) `local_mongodb_hybrid` (`$text` + cosine similarity, `atlas_vector_search: false`), and reads sanitized live operational metrics through scoped read tools (`operational_tools.py`).
- **Fraud Simulation Lab (`simulation_service.py`, `SimulationLabPage.tsx`):** Persists synthetic test scenarios in dedicated `simulations` / `simulation_executions` collections (`is_synthetic: true`), prevents duplicate concurrent runs via atomic `409 Conflict` DB locking, computes 3 engine counterfactuals (`clean_behavioral_velocity`, `no_graph_links`, `visual_evidence_unavailable`), and renders an 8-section structured justification panel without touching operational claims or emails.
- **Bulk Import (`bulk_import_service.py`, `bulk_zip_package.py`):** Validates `.xlsx` workbooks (`<= 10 MB`, `<= 500` rows) and `.zip` evidence packages (path-traversal protection, Pillow image validation, exact semicolon-delimited filename matching), computes SHA-256 `canonical_claim_fingerprint` duplicate checks, auto-assigns Delivery Agents, and triggers previews automatically in `BulkImportModal` guarded by `AbortController` session IDs.
- **Tamper-Evident Audit Logs (`audit/logger.py`):** Computes chained SHA-256 digests over `(sequence, timestamp, actor_id, event_type, record_ref, details, prev_hash)`. Re-verified live (`856+` active entries + `118` preserved Atlas archive entries).

---

## 4. Testing Summary, Honest Limitations & Future Scope
- **Testing:** Automated backend verification runs cleanly via Pytest (`backend/tests/`, isolated `return_shield_ai_test` DB dropped post-run), frontend verification via Vitest + React Testing Library (`App.test.tsx`, mocked `fetch`), plus TypeScript compilation (`tsc -b`) and Vite production bundling (`vite build`), alongside multi-role live browser checks. *(Exact latest pass/fail numbers from this session are documented in `FINAL_SUBMISSION_STATUS.md`.)*
- **Current Limitations:**
  1. Academic/synthetic data only — no real merchant transactions or calibrated statistical fraud probabilities (`calibrated_probability_available=False`).
  2. Uploaded images reside on local filesystem (`data/uploads/`) rather than distributed S3/GCS storage.
  3. Chatbot uses `local_mongodb_hybrid` retrieval rather than managed Atlas `$vectorSearch`.
  4. Rate limiter uses per-process in-memory `deque` buckets rather than distributed Redis.
  5. Behavioral analytics executes sequential per-customer queries over Atlas WAN (`~5s` latency on `40` customers).
- **Future Scope:** Move uploaded media to pre-signed S3/GCS buckets, enable managed Atlas `$vectorSearch`, replace in-memory rate limiting with Redis, batch behavioral cohort queries into MongoDB aggregation pipelines, and add calibrated post-dispute model evaluation once genuine labeled outcomes accumulate.
