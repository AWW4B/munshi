# Munshi Production Deployment & Verification Guide

This document summarizes the changes, production connection parameters, and exact VM deployment instructions for the `agent-integration` branch.

---

## 1. Summary of Changes

### Removed
- **All Dummy & Sample Data:** Deleted `cloud/munshi_cloud/static/common/samples.js` (invented "Bilal Medical Store" data), `agent/examples/create_demo.py`, `agent/examples/demo_pos.sql`, and `scripts/make_test_shop.py`.
- **Demo Mode:** Removed `CONFIG.allowSample`, `sampleOn`, `setSample`, `demoAllowed`, demo alert banners, and `sample_data_allowed` in `GET /api/me`.
- **Silent SQLite Fallback:** CLI commands (`create-staff`, `create-developer`, `create-admin`) strictly refuse SQLite fallback when `MUNSHI_ROLE=cloud` outside local development.
- **Old Agent & Standalone Gateway:** Deleted standalone FastAPI connector agent (`:8765`), WebSocket endpoints (`/agent/ws`), and old gateway files.

### Added & Kept
- **In-Process POS Agent:** Runs inside the hub process on the shop computer. Reads the POS schema and answers fixed screens via deterministic SQL with zero model calls. Free-text questions (`ask`) query through the cloud AI proxy.
- **Cloud AI Proxy (`POST /api/agent/chat`):** Cloud-role endpoint that forwards LLM requests with `trace=None` (zero prompt text, schema text, or row data is stored in Logs DB or telemetry).
- **Self-Service Owner Signup (`POST /api/auth/signup`):** Public rate-limited endpoint on cloud role. Creates tenant on a trial plan (`quota=50`) and owner account.
- **Admin Operator Role & CLI (`create-admin`):** CLI tool prompting via `getpass`. Admin operators can create and manage staff accounts from `/admin/`.
- **Desktop POS Setup & Mapping Review UI:** New `Shop data & POS` screen in Settings for linking the shop PC, choosing POS database source, reviewing and confirming schema mappings, selecting allowed tables, configuring business glossary, and submitting verified queries.
- **Cloud Portal Account View:** `/app/` on the cloud role automatically hides Ask and POS screens, displaying only Account & Settings.

---

## 2. Fastembed / Model File Downloads Explanation

### What files were downloaded?
When the new POS agent initializes its schema search (RAG) for the first time, if the `fastembed` library is installed, it downloads the lightweight **`sentence-transformers/all-MiniLM-L6-v2`** local ONNX model files:
- `model.onnx` (~80-90 MB)
- `tokenizer.json`, `tokenizer_config.json`, `special_tokens_map.json`, `config.json`
- Cached locally in `~/.cache/fastembed` (Linux/Mac) or `%LOCALAPPDATA%` (Windows).

### Is it doing the same as the zip agent?
- **Embedding Model:** Yes, it uses the same ONNX embedding model for semantic vector search across table and column names.
- **Offline Fallback:** If internet access is unavailable or `fastembed` is not installed, it falls back to a built-in feature hashing embedder (`LocalEmbedder._hash` with BLAKE2b) which downloads **0 files** and operates 100% offline.
- **Crucial Privacy Difference:**
  1. The zip agent indexed **raw table rows and sample customer/product values** (e.g. "Pepsi", "cash", customer names).
  2. The current POS agent indexes **SCHEMA METADATA ONLY** (table names, column names, column types, foreign keys). No customer names, sales figures, or product rows are ever indexed.
  3. The zip agent used direct provider API keys. The current agent uses **Munshi Cloud AI proxy** with an enrolled agent token; no provider key is stored on the shop PC.

---

## 3. Production Connection Configuration

- **API Base URL:** `https://munshi-api-fast.duckdns.org`
- **CORS Allowed Origins:**
  `MUNSHI_SITE_ORIGINS=https://munshi-api-fast.duckdns.org`
  *(If marketing site domain is deployed on Cloudflare Pages, append its origin, e.g. `,https://munshi.pk`)*
- **Desktop (Tauri):** Default `DEFAULT_CLOUD_URL = "https://munshi-api-fast.duckdns.org"` in `apps/desktop/src-tauri/src/main.rs`.
- **Mobile (Capacitor Android):** `apps/mobile/capacitor.config.prod.json` sets `allowNavigation: ["munshi-api-fast.duckdns.org"]` with `cleartext: false`.
- **Smoke Test Tool:** `scripts/smoke_prod.py --base-url https://munshi-api-fast.duckdns.org` (never run against production during maintenance; use with an SSH tunnel or when instructed).

---

## 4. Production VM Deployment Steps

Follow these exact steps on the Oracle Cloud VM:

### Step 1: Pull the latest branch
```bash
cd /opt/munshi  # or repo root on VM
git fetch origin
git checkout agent-integration
git pull origin agent-integration
```

### Step 2: Upgrade Python packages
```bash
source /opt/munshi/venv/bin/activate
# Cloud only: do NOT install ./agent on the VM
pip install --upgrade ./protocol "./cloud[oracle]"
```

### Step 3: Run database migrations and doctor check
```bash
# Migrates logs database (applies 002 and 003_agent_events)
python -m munshi_cloud db-migrate --target logs
python -m munshi_cloud doctor
```

### Step 4: Configure environment variables
In `/etc/munshi/munshi.env`:
```bash
MUNSHI_ROLE=cloud
MUNSHI_SITE_ORIGINS=https://munshi-api-fast.duckdns.org
MUNSHI_TRUSTED_PROXIES=127.0.0.1,::1
```

### Step 5: Restart the Munshi systemd service
```bash
sudo systemctl restart munshi
curl -I https://munshi-api-fast.duckdns.org/healthz
```

### Step 6: Create the first admin operator
```bash
sudo -u munshi env $(cat /etc/munshi/munshi.env | xargs) python -m munshi_cloud create-admin --username <your_admin_username>
```
*(Prompts securely for password without leaving credentials in shell history or process table).*

---

## 5. Verification Results
- **Pytest Suite:** 1153 passed, 22 skipped, 0 failed.
- **Oracle Migration Check:** `python scripts/generate_oracle_sql.py --check` OK.
- **Frontend Assets & Urdu Localization:** 54 passed in `tests/test_frontend_assets.py`.
- **Ruff:** All checks passed.
