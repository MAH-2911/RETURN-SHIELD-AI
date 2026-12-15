# Return Shield AI — Academic Demonstration Guide

## Step-by-Step Live Demonstration Flow

1. **Login (Screen 1 — `/login`)**
   - Sign in as Senior Fraud Analyst (`ananya.sharma@returnshield.in` / `Analyst@1234`) or System Administrator (`admin@returnshield.in` / `Admin@1234`).
   - Show that public registration is disabled and JWT + Argon2id security is enforced.

2. **Risk Intelligence Dashboard (Screen 2 — `/dashboard`)**
   - Review live MongoDB-backed KPIs, daily intake vs flagged chart, risk category distribution, INR return trends, and recent suspicious claims.

3. **Return Claims & Ingestion (Screen 3 — `/claims`)**
   - Demonstrate search, risk/status filtering, sorting, pagination, and CSV export.
   - Click **New Customer + Order** or **Create Claim** to ingest a fresh claim directly into MongoDB.

4. **AI Investigation Workstation (Screen 4 — `/workstation/CLM-2085`)**
   - Inspect Customer Profile, Order Details, and Prior Claims for `CLM-2085` (Rohan Deshmukh, Wireless Headphones ₹4,999).
   - Click **Re-Run 7-Agent Investigation** and expand `AG-01` through `AG-07` to show execution times, tools, and `OBSERVED` / `INFERRED` / `HYPOTHESIS` findings.
   - Highlight the **Safeguards & Counter-Evidence** card (missing courier weight scored neutrally at 0).

5. **Fraud Network Graph (Screen 5 — `/fraud-network`)**
   - Click nodes/edges in the interactive Cytoscape.js graph showing `CUST-1048` linked to `CUST-1402` via `DEV-44109`.

6. **Visual Evidence Inspector (Screen 6 — `/evidence-inspector`)**
   - Upload a test PNG/JPG image, inspect SHA-256, perceptual hashes (`pHash`/`dHash`), difference overlay, EXIF-neutral policy, and evidentiary disclaimer.

7. **Behavioral Analytics & Risk Intelligence (Screens 7–8 — `/behavioral-analytics`, `/risk-intelligence`)**
   - Show Isolation Forest outliers alongside `CUST-2410` marked `Insufficient History (<3 orders)`.
   - Show synthetic benchmark metrics clearly distinguished from calibrated live probabilities.

8. **Fraud Simulation Lab (Screen 9 — `/simulation-lab`)**
   - Run scenarios like **Empty-Box Allegation** or **Normal Customer** and optionally persist a synthetic claim into MongoDB.

9. **Analyst Review, Reports & Audit Logs (Screens 10–13 — `/review-center`, `/reports`, `/policies`, `/audit-logs`)**
   - Record a final human analyst decision in Review Center or Workstation.
   - Verify the SHA-256 hash chain in **Audit Logs**.
   - Export a printable **PDF Investigation Dossier** from **Reports**.

10. **Admin Controls (Screens 14–15 — `/users`, `/settings`)**
    - Sign in as `admin@returnshield.in` to demonstrate user provisioning, RBAC enforcement, live MongoDB ping latency, and collection counts.
