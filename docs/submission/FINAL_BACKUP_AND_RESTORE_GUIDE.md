# RETURN SHIELD AI — FINAL BACKUP AND RESTORE GUIDE

**Backup Location (Outside Git Repository):** `C:\RETURN-SHIELD-AI-BACKUPS\return_shield_ai_20261224_161809Z\`  
**Manifest File:** `C:\RETURN-SHIELD-AI-BACKUPS\return_shield_ai_20261224_161809Z\BACKUP_MANIFEST.md`  
**Prior Pre-Submission Migration Archive Preserved:** `C:\MongoBackups\return_shield_ai_backup_20261224_134834Z\` (untouched)  

---

## 1. Backup Inventory & Checksums (`SHA-256`)

| Component | Archive / Folder | Counts | Encryption | SHA-256 Checksum |
|---|---|---|---|---|
| **Source Code & Docs** | `source/` | `187` files (includes `GIT_COMMIT_METADATA.txt`, `.env.example`, templates, tests, docs) | Unencrypted (secrets excluded) | Per-file checksums inside `BACKUP_MANIFEST.md` |
| **MongoDB Atlas Database** | `database_backup.tar.gz.enc` | `34` collections, `1,744` documents (`CANONICAL` Extended JSON + `.indexes.json`) | OpenSSL AES-256-CBC + PBKDF2 (`100,000` iter) | `8e6307edba7358b12c88482b99f2f88cdf8791071eed8aa778fb45011ca6ada3` |
| **Evidence & Product Catalog** | `evidence_catalog_backup.tar.gz.enc` | `299` upload files + `28` catalog SKU images | OpenSSL AES-256-CBC + PBKDF2 (`100,000` iter) | `2e01407bd8b6cffdc19c1e52f2e3a42339ab1b9cb2c458a6d24045092f6619fa` |

> **Security Rule:** Neither the encryption passphrase nor `.env` credentials/MongoDB URIs are stored anywhere inside `C:\RETURN-SHIELD-AI-BACKUPS\` or `docs/`. Store the archive unlock passphrase in your external password manager.

---

## 2. Isolated Restore Verification Summary (`2026-12-24`)

Before finalizing submission, the encrypted archives and `source/` copy were verified against a completely isolated temporary directory and isolated local MongoDB database (`rs_restore_verify_20261224_161809Z` on `127.0.0.1:27017` — never touching production Atlas):

- **Tracked Secret Leak Scan (`source/`):** `0` `.env*` secret files (`[]`).
- **Decrypted File SHA-256 Integrity:** `0` DB file mismatches; `0` evidence/catalog file mismatches.
- **Collection & Document Parity:** `34/34` collections restored with `0` count mismatches (`1,744` total docs).
- **BSON & Index Fidelity:** `ObjectId` BSON types preserved (`True`); `0` index creation errors across all unique, partial (`unique_single_admin_role`), TTL, and `$text` indexes.
- **Referential Integrity:** `0` orphan references across `claim->customer`, `claim->order`, `evidence->claim`, `investigation->claim`, and `agent_executions->claim`.
- **Audit Hash Chains:** Active chain (`856` entries) `verified: True`; Seed archive chain (`118` entries) `verified: True`.
- **Isolated Application Boot Check:** Booted FastAPI `create_app()` from restored temp `source/backend` pointing at isolated local DB `rs_restore_verify_20261224_161809Z`; `GET /api/v1/system/health` returned `HTTP 200` (`connected: True`, `latency_ms: 4.54`).
- **Cleanup:** Temporary verification directory and `rs_restore_verify_20261224_161809Z` database dropped cleanly after verification.

---

## 3. Step-by-Step Recovery Procedure

1. **Verify Encrypted Archive Integrity (PowerShell):**
   ```powershell
   Get-FileHash -Algorithm SHA256 C:\RETURN-SHIELD-AI-BACKUPS\return_shield_ai_20261224_161809Z\database_backup.tar.gz.enc
   Get-FileHash -Algorithm SHA256 C:\RETURN-SHIELD-AI-BACKUPS\return_shield_ai_20261224_161809Z\evidence_catalog_backup.tar.gz.enc
   ```
   Confirm digests match Section 1.

2. **Decrypt Archives Using OpenSSL (`C:\Program Files\Git\usr\bin\openssl.exe`):**
   ```powershell
   & "C:\Program Files\Git\usr\bin\openssl.exe" enc -d -aes-256-cbc -pbkdf2 -iter 100000 -in database_backup.tar.gz.enc -out database_backup.tar.gz
   & "C:\Program Files\Git\usr\bin\openssl.exe" enc -d -aes-256-cbc -pbkdf2 -iter 100000 -in evidence_catalog_backup.tar.gz.enc -out evidence_catalog_backup.tar.gz
   tar -xzf database_backup.tar.gz
   tar -xzf evidence_catalog_backup.tar.gz
   ```

3. **Restore Source & Environment:**
   - Copy `source/` to your clean destination directory.
   - Recreate Python virtual environment (`python -m venv backend\.venv`, `pip install -r backend\requirements.txt`) and Node packages (`cd frontend; npm install`).
   - Copy `.env.example` to `.env` and populate fresh secrets (`MONGODB_URI`, `JWT_SECRET_KEY`, `GEMINI_API_KEY`, `SMTP_*`, `ADMIN_*`).
   - Move extracted `evidence_catalog/uploads/` -> `data/uploads/` and `evidence_catalog/catalog/` -> `data/catalog/`.

4. **Restore MongoDB Collections & Indexes (Into an Isolated Target Database First):**
   - Load each `<collection>.ejson` with `bson.json_util.loads(...)` so `ObjectId` and `datetime` BSON types remain intact.
   - Recreate non-`_id` indexes from `<collection>.indexes.json` (translating `$text` index `weights` fields cleanly).
   - Run `verify_audit_chain(db)` and confirm `GET /api/v1/system/health` passes before switching traffic.
