# RETURN SHIELD AI — FINAL REMAINING TASKS & KNOWN LIMITATIONS

**Audit Date:** 2026-12-24  
**Base Pushed Commit:** `5478f6355874878b15daace52914b5767feb005a` (`fix: correct OCR cardinal orientation detection`)  
**Release Candidate Status:** Local Simulation Lab + Responsive TopBar changes tested and ready for review/push approval (`master`, local unpushed). Not claimed production-ready.

---

## 1. Known Architectural & Integration Limitations
1. **Local Filesystem Evidence Storage:** Uploaded evidence files (`25` operational images referenced in Atlas `evidence`, plus `data/catalog/` baselines and historical unreferenced files in `data/uploads/`) rely on local disk paths (`UPLOAD_DIR`) rather than cloud object storage (`S3`/`GCS`). Deploying the backend on another host requires syncing `data/uploads/` or migrating to object storage.
2. **Local Hybrid Vector Search (`atlas_vector_search: false`):** Chatbot retrieval operates using `local_mongodb_hybrid` over `52` indexed chunks (`chatbot_document_chunks`) rather than a managed MongoDB Atlas Vector Search `$vectorSearch` index.
3. **External SMTP Inbox Delivery (`NOT TESTED` Post-Migration):** SMTP configuration (`smtp.gmail.com:587`, STARTTLS, `16`-character App Password) and historical delivery logs (`44` migrated `email_deliveries` rows) are verified, while live external recipient inbox delivery was intentionally withheld during Atlas regression tests to prevent unwanted emails to real inboxes (`USR-DLV-01`).
4. **Behavioral Analytics Atlas WAN Latency:** `GET /api/v1/analytics/behavioral` takes `~5s` under idle load (and timed out `>20s` when competing with concurrent Pytest database seeding on Atlas) due to sequential per-customer queries across `40` customers; batching customer order queries into single aggregations is a future optimization.
5. **Single-Process Rate Limiting & Withheld Calibrated Probabilities:** Rate limiting uses an in-memory bounded `deque` (`2048` IP cap), and calibrated fraud probabilities remain withheld (`calibrated_probability_available=False`) until reconciled post-dispute ground-truth labels accumulate.

---

## 2. Features Intentionally Scoped Out or Untested in Live Prod
1. **Docker Compose Container Execution (`NOT TESTED`):** `docker-compose.yml` is maintained, but native Windows Python `3.14` Uvicorn + Vite + MongoDB Atlas were used for all test sessions.
2. **Unreferenced `data/uploads/` Cleanup (Requires Separate Approval):** `data/uploads/` holds `241` previously identified unreferenced files plus `9` Pytest-generated test files (`275` total files excluding `.gitkeep`, alongside the `25` operational DB evidence files). Preserved untouched per no-cleanup policy.
3. **Simulated Counterfactual Scope:** Simulation Lab computes `3` real in-memory engine counterfactuals (`clean_behavioral_velocity`, `no_graph_links`, `visual_evidence_unavailable`) from preset factor baselines rather than executing full multi-customer NetworkX rebuilds per simulation.
4. **Pending User Action:** Review the staged/uncommitted Simulation Lab + TopBar changes and approve `git push origin master` when ready.
