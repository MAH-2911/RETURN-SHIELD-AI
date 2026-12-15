# Return Shield AI — System Architecture

## 1. High-Level Architecture
Return Shield AI uses a decoupled three-tier architecture:
1. **Presentation Layer (React + TypeScript + Vite):** 15 screens following the Stitch enterprise design system (`#F7F8FA` warm canvas, `#202833` charcoal sidebar, `#315F91` muted corporate blue accents, `Inter` + `Spline Sans Mono`, INR `₹` formatting). Uses TanStack Query for server state synchronization, Recharts for analytics charts, and Cytoscape.js for interactive network graphs.
2. **Application & Agentic Layer (FastAPI + Python):** REST APIs under `/api/v1` secured by Argon2id password hashing, HS256 JWT tokens, and role-based access control (`System Administrator`, `Investigation Supervisor`, `Senior Fraud Analyst`, `Fraud Analyst`).
3. **Persistence Layer (MongoDB):** 15 indexed collections storing users, customers, orders, products, return claims, evidence metadata, investigations, agent executions, risk assessments, fraud relationships, policies, analyst decisions, tamper-evident audit logs, notifications, and model metadata.

## 2. Seven Specialist Agent Pipeline
Executed deterministically and coordinated by `app/agents/orchestrator.py`:

| Code | Specialist Agent | Core Tools & Logic | Fallback Behavior |
|---|---|---|---|
| `AG-01` | Claim Analysis Agent | Order-vs-claim consistency, outbound/inbound weight variance, `SequenceMatcher` prior-reason similarity | Neutral score (`0`) if order missing or courier weight pending |
| `AG-02` | Graph Investigation Agent | NetworkX connected components across customers, devices, IPs, PINs, orders, claims | Returns empty cluster links safely |
| `AG-03` | Visual Evidence Agent | Pillow, ImageHash (`pHash`/`dHash`/`aHash`), OpenCV histogram & spatial diff, optional Tesseract OCR | Skipped neutrally (`0`) if no photos uploaded; missing EXIF never penalized |
| `AG-04` | Behavioral Analysis Agent | Scikit-learn `IsolationForest`, 90-day refund frequency, latency, high-value skew | Marks `insufficient_history` if `< 3` historical orders; deterministic fallback if cohort `< 6` |
| `AG-05` | Risk Intelligence Agent | 5-factor weighted scoring (`25/25/25/15/10`), separate confidence & completeness, Critical-tier 2-factor rule | Missing factors scored at `0` without upward renormalization |
| `AG-06` | Policy Recommendation Agent | Evaluates active MongoDB policy (`POL-v4.2`) return windows, value/photo/serial triggers, escalations | Uses default baseline policy if none active |
| `AG-07` | Explanation Agent | Synthesizes `OBSERVED`, `INFERRED`, `HYPOTHESIS` findings via optional LLM adapter | Deterministic clinical analyst summary template |

## 3. Tamper-Evident Audit Logging
Every security-critical event (`USER_LOGIN`, `CLAIM_CREATED`, `EVIDENCE_UPLOADED`, `INVESTIGATION_EXECUTED`, `RISK_CALCULATED`, `ANALYST_DECISION_RECORDED`, `POLICY_PUBLISHED`, `USER_CREATED`) is appended to `audit_logs` with sequential numbering and a SHA-256 digest computed over `(sequence, timestamp, actor_id, event_type, record_ref, details, prev_hash)`. The `/api/v1/audit-logs/verify` endpoint recomputes the entire chain to detect tampering.
