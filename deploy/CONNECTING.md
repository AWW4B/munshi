# Munshi Connection and Deployment Guide

## 1. Production Service Addresses

- **API Base URL:** `https://munshi-api-fast.duckdns.org`
- **CORS Allowed Origins:**
  - `MUNSHI_SITE_ORIGINS=https://munshi-api-fast.duckdns.org`
  - (If a separate marketing site domain on Cloudflare Pages is deployed, append its origin e.g. `https://munshi-api-fast.duckdns.org,https://munshi.pk`).

### Client Configuration Defaults
- **Desktop (Tauri):** Default `BUILD_CLOUD_URL` compiled fallback is `https://munshi-api-fast.duckdns.org`. Can be overridden via `MUNSHI_CLOUD_URL` environment variable at compile time or in Settings UI.
- **Mobile (Capacitor Android):** `apps/mobile/capacitor.config.prod.json` sets `allowNavigation: ["munshi-api-fast.duckdns.org"]` with `cleartext: false`.

---

## 2. Privacy & Data Boundaries: What Leaves the Shop PC

When a shop computer runs the in-process POS agent and connects through the Munshi Cloud AI proxy:

### Sent to Cloud AI Proxy:
1. **Schema Text:** Table names, column names, column types, and inferred foreign keys/joins needed for schema linking.
2. **User Question:** The natural-language query entered by the user.
3. **Query Results (Conditional):** If and only if `MUNSHI_AGENT_SEND_ROWS=on` (default: on), up to **50 sample rows** of SQL query results are sent to help the language model synthesize a natural-language answer. If set to `off`, rows never leave the shop PC; result aggregation and phrasing are performed locally.

### Never Sent:
- The underlying SQLite / POS database file is **never transferred or uploaded**.
- POS column mappings and internal glossary definitions stay local (only relevant schema descriptions in the prompt leave).
- No shop passwords, API keys, or raw customer lists are uploaded.

### Cloud Storage & Observability Guarantees:
- Calls to the language model via the AI proxy (`POST /api/agent/chat`) execute with `trace=None`.
- Observability logs (`ai_requests`, `ai_calls`, `agent_events`) store only quantitative metadata (token counts, execution time, model provider, timestamp, status). **Zero prompt, schema, or row content is stored in logs or database tables.**

---

## 3. Creating the First Admin Account on Production

On the production VM:
```bash
# Ensure /etc/munshi/munshi.env is loaded or current shell has DB environment variables
sudo -u munshi env $(cat /etc/munshi/munshi.env | xargs) python -m munshi_cloud create-admin --username <admin-user>
```
- Prompts securely for password using `getpass` (no credentials in shell history or process list).
- Enforces strict cloud-role validation: refuses silent SQLite fallback in cloud role, and refuses connecting as the Oracle `ADMIN` master user (must use dedicated application schema user).
- Creates an operator with role `admin` capable of creating and managing staff and developer accounts from `/admin/`.

---

## 4. Endpoints Called by Clients

### Authentication & Account
- `POST /api/auth/login` - User login (owner, staff, admin, etc.)
- `POST /api/auth/logout` - Revoke session token
- `POST /api/auth/signup` - Public self-service signup for shop owners (trial plan, rate-limited)
- `GET /api/me` - Current session and tenant details
- `GET /api/plan` - Tenant subscription plan and query limits

### Device Pairing & Mobile
- `POST /v1/devices/enroll` - Enroll a mobile device
- `GET /v1/devices/me` - Current device status
- `GET /v1/devices` - List devices for tenant
- `POST /v1/auth/session` - Obtain device session
- `POST /v1/auth/logout` - Invalidate device session
- `POST /v1/pairing/start` - Initiate pairing code
- `POST /v1/pairing/claim` - Claim pairing code
- `GET /v1/pairing/pending` - Pending pairing requests
- `GET /v1/pairing/{id}` - Status of pairing request
- `POST /v1/pairing/{id}/decision` - Approve / decline pairing
- `GET /v1/entitlements` - Feature entitlements for tenant

### Team Management
- `POST /api/team/invite` - Invite accountant or viewer
- `POST /api/team/join` - Join tenant team

### Shop PC Agent Link & Proxy
- `POST /api/shop/agent-code` - Owner requests one-time code to link shop PC
- `POST /api/agent/enroll` - Shop PC claims one-time code and receives agent token
- `POST /api/agent/chat` - Shop PC proxies LLM query with schema and question
- `POST /api/agent/logs` - Shop PC sends sanitized agent event logs

### Hub Local POS Endpoints (Shop PC LAN only; blocked on public cloud)
- `GET /api/pos/status` - In-process POS agent status
- `GET /api/pos/candidates` - Auto-detected POS databases
- `POST /api/pos/source` - Set active POS database path
- `GET /api/pos/mapping` - Get schema mapping and confidence
- `POST /api/pos/mapping` - Save mapping overrides
- `POST /api/pos/tables` - Update table allowlist
- `POST /api/pos/glossary` - Update business glossary
- `POST /api/pos/feedback` - Submit user feedback on SQL answers
- `POST /api/pos/link` - Link hub with one-time code from cloud

### General & Diagnostics
- `GET /healthz` - Health and uptime probe
- `POST /api/ask` - Ask assistant natural language question
- `POST /api/ask/voice` - Ask assistant via voice query

---

## 5. VM Deployment Steps

1. **Pull the branch on the VM:**
   ```bash
   cd /opt/munshi  # or repo root
   git fetch origin
   git checkout agent-integration
   git pull origin agent-integration
   ```
2. **Upgrade packages (cloud only; do NOT install agent on the VM):**
   ```bash
   source /opt/munshi/venv/bin/activate
   pip install --upgrade ./protocol "./cloud[oracle]"
   ```
3. **Run Logs database migrations and doctor check:**
   ```bash
   python -m munshi_cloud db-migrate --target logs
   python -m munshi_cloud doctor
   ```
   *(Applies `003_agent_events.sql`; then run it again with `--target core` for `002_users_roles_and_profile.sql`. Both prompt for the Oracle ADMIN password.)*
4. **Configure environment `/etc/munshi/munshi.env`:**
   ```bash
   MUNSHI_ROLE=cloud
   MUNSHI_SITE_ORIGINS=https://munshi-api-fast.duckdns.org
   MUNSHI_TRUSTED_PROXIES=127.0.0.1,::1
   ```
5. **Restart service and verify health:**
   ```bash
   sudo systemctl restart munshi
   curl -I https://munshi-api-fast.duckdns.org/healthz
   ```
6. **Create the initial admin user:**
   ```bash
   sudo -u munshi env $(cat /etc/munshi/munshi.env | xargs) python -m munshi_cloud create-admin --username admin
   ```
