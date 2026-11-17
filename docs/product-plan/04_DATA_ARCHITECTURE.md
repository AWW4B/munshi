# 04: Data architecture (three database categories)

| | Category 1: Munshi internal | Category 2: Munshi-provided shop DB | Category 3: Customer's existing DB |
|---|---|---|---|
| Owner | Munshi | The shop | The shop |
| Where | AWS RDS PostgreSQL | Shop PC only | Shop PC, shop LAN, or the shop's own online host |
| Engine | PostgreSQL 16+ | SQLite + SQLCipher | SQLite, MySQL/MariaDB, PostgreSQL, SQL Server, MongoDB |
| Who connects | API and worker services only | Munshi Core only | Munshi Core only |
| Credentials | Secrets Manager | Key sealed by DPAPI (+TPM) on the PC | Windows Credential Manager / DPAPI on the PC |
| Backups | RDS automated + point-in-time recovery | Local backup to a customer-chosen destination; **never** Munshi storage | The customer's responsibility; Munshi reads only |
| Writes by Munshi | Yes | Yes (Munshi is the app for this data) | **No.** Read-only. |

**Rule:** no operational shop record (sale, purchase, payment, customer ledger, stock level, supplier) is persisted in Category 1. Two documented exceptions: (a) the encrypted AI request records and memory you asked for (U4), retained 30 days for raw content; (b) the WhatsApp message log keeps phone numbers only as salted hashes, plus delivery status.

## 1. Logical data model (shared by Categories 2 and 3)
The protocol catalog (`protocol/munshi_protocol/catalog.py`) is the logical model: datasets `customer_balances`, `stock`, `sales`, `sale_items`, `purchases`, `supplier_balances`, `expiring_stock` (and their logical columns). Category 2 implements it natively. Category 3 maps onto it (Abdul's adapter mappings). AI orchestration only ever produces specs against this catalog, so **no database-specific logic reaches the cloud**.

New in `CATALOG_VERSION` 2 (additive): `entries` (Munshi-entered transactions), `customers` (contact + credit limit), `products`. NexoPOS and BYO adapters may leave these unmapped; `available_spec` (Abdul) already handles missing fields.

## 2. Category 1: Munshi internal PostgreSQL

### 2.1 Schemas
`core` (identity, tenancy, devices, entitlements), `relay` (approval grants and their audit), `ai` (requests, calls, snapshots, memory), `wa` (WhatsApp accounts and message log), `ops` (team console users and audit), `eval`.

### 2.2 `core`
```sql
core.tenants(id uuid pk, name text not null, status text check (status in ('active','suspended','closed')) default 'active',
  plan_code text not null default 'pilot', created_at timestamptz not null default now())
core.shops(id uuid pk, tenant_id uuid not null references core.tenants, name text not null, timezone text not null default 'Asia/Karachi',
  data_mode text not null check (data_mode in ('nexopos','local_db','byo')), created_at timestamptz)
core.users(id uuid pk, tenant_id uuid references core.tenants, username citext unique not null, display_name text, phone_e164 text,
  phone_verified_at timestamptz, password_hash text not null, role text not null check (role in ('owner','accountant','salesman','viewer')),
  active bool not null default true, failed_logins int not null default 0, locked_until timestamptz, mfa_required bool default false,
  created_at timestamptz)                                     -- unique (tenant_id, phone_e164) where phone_e164 is not null
core.user_sessions(id uuid pk, user_id uuid not null references core.users, device_id uuid references core.devices,
  refresh_hash bytea unique not null, family_id uuid not null, created_at, last_used_at, expires_at, revoked_at, revoke_reason text)
core.devices(id uuid pk, tenant_id uuid not null, shop_id uuid not null references core.shops, kind text check (kind in ('desktop','mobile')),
  label text, platform text, app_version text, key_thumbprint bytea unique not null, public_key_der bytea not null,
  key_protection text check (key_protection in ('tpm','strongbox','tee','software')), attestation jsonb,
  status text check (status in ('pending','active','suspended','revoked')) not null, enrolled_by uuid references core.users,
  approved_by uuid references core.users, created_at, approved_at, last_seen_at, revoked_at, revoke_reason text)
  -- partial unique index: one active desktop per shop
core.device_certificates(serial bytea pk, device_id uuid not null references core.devices, not_before, not_after,
  status text check (status in ('active','superseded','revoked')), issued_at)
core.pairing_codes(id uuid pk, shop_id uuid not null, desktop_device_id uuid not null, code_hash bytea not null, expires_at timestamptz not null,
  used_at timestamptz, attempts int default 0)                -- TTL 5 min, single use, max 5 attempts
core.entitlement_plans(code text pk, name text, features jsonb not null, limits jsonb not null)
   -- features: {"ask":true,"voice":true,"whatsapp":true,"reports":true,"byo_db":true,"trusted_grant":true,...}
   -- limits:   {"max_mobile_devices":3,"monthly_questions":1000,"whatsapp_monthly":500}
core.entitlement_overrides(id uuid pk, tenant_id uuid not null, shop_id uuid, device_id uuid, feature text not null,
  effect text check (effect in ('allow','deny')) not null, limit_value int, reason text not null, set_by uuid not null,
  starts_at timestamptz default now(), ends_at timestamptz, created_at)
core.audit_log(id bigint identity pk, at timestamptz default now(), actor_kind text, actor_id uuid, tenant_id uuid, shop_id uuid,
  device_id uuid, action text not null, target text, detail jsonb, ip inet)   -- append-only trigger (port of the existing one)
```
**Effective entitlement** = plan features and limits → overridden by tenant overrides → shop → device (deny wins at the same level; time-bounded). Computed by `entitlements.resolve(tenant, shop, device)`, cached 60 s in Redis, invalidated on change. Billing later only edits `plan_code` and overrides; no schema change (requirement met).

### 2.3 `relay` (POS access policy, extends Abdul's permission table)
```sql
relay.pos_discovery_permissions  -- Abdul's table, migrated as is (tenant_id pk, allowed, scope, granted_by/at, revoked_by/at, note)
relay.access_mode(shop_id uuid pk, mode text check (mode in ('strict','trusted')) not null default 'strict', changed_by uuid, changed_at)
relay.trusted_grants(id uuid pk, shop_id uuid not null, granted_by uuid not null, granted_via_device uuid not null,
  datasets jsonb not null,            -- {"customer_balances":["customer_name","balance_due"], ...} subset of the mapped fields
  channels text[] not null,           -- subset of {'mobile','whatsapp','desktop'}
  max_rows int not null default 500, max_queries_per_hour int not null default 60,
  starts_at timestamptz not null, expires_at timestamptz not null,           -- max 90 days, default 30
  status text check (status in ('active','suspended','revoked','expired')), suspended_reason text,
  revoked_by uuid, revoked_at timestamptz, scope_hash bytea not null, created_at)
relay.approvals(id uuid pk, shop_id uuid, request_id text, spec jsonb, scope_hash bytea, requested_at, expires_at,
  decided_at, decision text check (decision in ('allowed','denied','expired','cancelled')), decided_by uuid, decided_on_device uuid,
  path text check (path in ('desktop_local','mobile_remote','trusted_grant')))
```
The authoritative copy of the grant is **on the shop PC** (Core). The cloud copy is used for display, audit and fast rejection. Core enforces its own copy, which the owner signed (`06` §5).

### 2.4 `ai` (observability): defined in `07` §3.
### 2.5 `wa` (WhatsApp)
```sql
wa.accounts(id uuid pk, tenant_id uuid, shop_id uuid unique, waba_id text, phone_number_id text unique, display_phone text,
  business_token_ct bytea, token_key_id text, token_expires_at timestamptz, status text check (status in ('connecting','active','error','disconnected')),
  last_webhook_at, last_error text, connected_by uuid, connected_at, disconnected_at)
wa.authorized_senders(account_id uuid, user_id uuid, wa_id_hash bytea, verified_at, primary key(account_id, user_id))
wa.message_log(id bigint pk, account_id uuid, direction text, wa_message_id text, sender_hash bytea, kind text, status text,
  request_id text, error text, created_at)                    -- no message bodies; bodies live only in ai.* (encrypted)
wa.opt_outs(account_id uuid, phone_hash bytea, created_at, primary key(account_id, phone_hash))
```
### 2.6 `ops` (team console)
`ops.team_users` (merges `dev_users` and staff users; roles `dev_viewer`, `dev_analyst`, `dev_admin`, `ops_support`, `ops_admin`), `ops.team_sessions`, `ops.webauthn_credentials`, `ops.totp_secrets` (encrypted), `ops.team_audit` (append-only), `ops.settings`.

### 2.7 Isolation, indexes, retention
- **Row-level security** on every table with `tenant_id`: policies use `current_setting('munshi.tenant_id')`, set per transaction by `Store` for tenant-scoped requests. Team-console queries use a separate DB role with `BYPASSRLS` that has **read-only** grants on `ai`/`core` and no grants on decryption keys (decryption happens in the app with KMS).
- **Two DB roles:** `munshi_app` (DML on its schemas, no DDL) and `munshi_migrator` (DDL; used only by the migration job). The team console uses `munshi_console` (SELECT, plus DML on `ops`, `core.entitlement_overrides` and `core.devices.status`).
- **Indexes:** every FK; `(tenant_id, created_at)` on all `ai.*`; `(shop_id, status)` on devices and grants; `(phone_number_id)` on `wa.accounts`; GIN on `ai.requests.search_tsv`.
- **Partitioning:** `ai.requests`, `ai.calls`, `ai.context_snapshots`, `ai.memory_events`, `ai.prompt_snapshots` monthly by `created_at`.
- **Retention:** raw encrypted content columns nulled after 30 days (configurable 1–365, as in the portal setting); metrics rows kept 13 months; partitions older than 13 months dropped; audit logs kept 3 years; memory items as today (unused for 365 days → purged).
- **Backups:** RDS automated backups with 14-day point-in-time recovery; monthly snapshot copied to a second region; restore drill every quarter (`11` §6).

### 2.8 SQLite → PostgreSQL migration (Category 1)
1. Port `store.py`, `memory/store.py`, `telemetry.py`, `devportal/*` to a `Database` facade with two backends selected by `MUNSHI_DATABASE_URL` (`sqlite:///…` dev/tests, `postgresql://…` staging/prod). Tests run against both (Postgres via a service container in CI).
2. `memory_fts` (FTS5) → `memory_items.search_tsv tsvector` (config `simple`, since PostgreSQL ships no Urdu dictionary) + `pg_trgm` index for Roman Urdu fuzzy matches. Keep the existing scoring formula. Acceptance: the memory retrieval eval cases score the same or better.
3. One-off exporter `python -m munshi_cloud migrate-to-postgres --from file.sqlite --to $URL`: copies Category 1 tables, converts epoch REAL to `timestamptz`, ids to uuid where they are uuid strings, verifies row counts and checksums per table, and **skips and reports** Category 2 tables (they move to shop PCs, §3.4).

## 3. Category 2: Munshi-provided shop database (on the shop PC)

### 3.1 Placement and ownership
- File: `%ProgramData%\Munshi\shops\<shop_id>\munshi-shop.db`, SQLCipher-encrypted, WAL mode. ACL: SYSTEM and the Munshi service account full control; Administrators read; Users none.
- Key: random 256-bit, sealed with DPAPI machine scope and, if a TPM is present, wrapped by a TPM-resident key. An **owner recovery key** (24 words) is shown once at setup and must be written down; it is the only way to open a backup on a new PC. Munshi never sees it.

### 3.2 Schema (initial)
`customers(id, name, phone, credit_limit, notes, created_at, updated_at, deleted_at)`, `suppliers(...)`, `products(id, name, sku, unit, sale_price, cost_price, reorder_level, ...)`, `stock_moves(id, product_id, qty, kind, reason, entry_id, at)`, `entries(id, kind sale|purchase|payment_received|payment_made|expense, party_id, amount, items_json, note, status draft|confirmed|undone, created_by_user, created_on_device, confirmed_at, undone_at, source app|mobile|whatsapp|import)`, `entry_items`, `imports(...)`, `reminders(...)` (scheduled by Core; sending goes through the cloud send-only endpoint), `settings`, `local_audit` (append-only by trigger), `schema_version`. Views implement the catalog datasets (`customer_balances` = sum of entries per customer, and so on).

### 3.3 Backup and restore (customer-controlled only)
- Automatic **local** backups: daily at 23:00 (configurable), online backup API, kept 7 daily + 4 weekly, in `%ProgramData%\Munshi\backups\` (same disk: protects against corruption, not disk loss; the UI says so).
- **Customer-chosen destination** (optional): a folder path (USB drive, NAS share, or a folder synced by the customer's own OneDrive/Google Drive client). Munshi writes encrypted backup files there; it never calls any cloud storage API. The setup wizard recommends a USB drive and shows "last copied" status.
- Export: CSV/Excel per table, and a full `.munshibak` (the encrypted DB + manifest + SHA-256).
- Restore: new PC → install → "Restore from backup" → choose file → enter recovery key → integrity check → re-pair the device with the cloud (the old desktop device is revoked).
- Delete: "Delete all shop data" (owner + PIN + typed confirmation) securely deletes the DB file and backups in the default folder, then lists any other destinations the customer must clear themselves.

### 3.4 Moving today's cloud-held operational tables
For each existing tenant: (1) the cloud exposes a one-time, owner-authorized export of `entries`, `credit_limits`, `stock_adjustments`, `imports`, `reminders`, `owner_pins` (hash only), `tenant_settings` for that tenant over the authenticated Core link; (2) Core imports them into the local DB and returns per-table counts and checksums; (3) the cloud marks the tenant `ops_data_migrated_at` and **deletes** those rows 7 days later (grace period for re-export), recording the counts in `core.audit_log`. Shops in `nexopos` mode keep reading NexoPOS; Munshi-entered entries for them also live in the local DB.

## 4. Category 3: customer's existing database (adapters on Munshi Core)

### 4.1 Adapter interface (extends Abdul's `adapters.py`; his SQLite path becomes `SqliteAdapter` unchanged in behaviour)
```python
class Adapter(Protocol):
    engine: str                                    # 'sqlite' | 'mysql' | 'postgresql' | 'sqlserver' | 'mongodb' | 'nexopos' | 'munshi_local'
    def test_connection(self) -> ConnectionReport  # version, read-only check result, latency; never data
    def read_schema(self) -> Schema                # tables/collections, columns/fields (types, nullability), PK/FK, indexes; no rows
    def sample(self, table: str, *, limit: int = 3, mask: bool = True) -> list[dict]   # Abdul's semantics, approval-gated, local only
    def compile(self, spec: dict, mapping: Mapping) -> CompiledQuery   # SQL with bound params, or a Mongo aggregation pipeline
    def run(self, compiled: CompiledQuery, *, timeout_s: float, max_rows: int) -> QueryResult
    def close(self) -> None
```
- `adapter.json` (Abdul's file) gains `engine`, `connection` (host, port, database, TLS mode, **`credential_ref`**, never the secret), `schema_hash`, `mapping`, `mapping_version`. Old files without `engine` are read as `sqlite` (backward compatible).
- SQL engines: identifiers only from the reviewed mapping, quoted per dialect; values always bound; a single `SELECT` with `LIMIT`/`TOP`; per-engine statement timeout (`max_execution_time`, `statement_timeout`, `SET LOCK_TIMEOUT` plus a client timeout).
- MongoDB: the spec compiles to `$match`/`$group`/`$project`/`$sort`/`$limit` only, with `maxTimeMS`. `$where`, `$function`, `$accumulator`, `$lookup`, `$out` and `$merge` are rejected by an allow-list.
- **Read-only enforcement, layered:** (1) the setup wizard asks for a read-only account, shows the exact `GRANT` statements to create one, and **tests** it by attempting a harmless write in a rolled-back transaction (SQL) or checking `connectionStatus` roles (Mongo). Without read-only proof, the adapter is marked "unsafe account" and the owner must tick an explicit acknowledgement. (2) Read-only sessions (`SET SESSION TRANSACTION READ ONLY`, `default_transaction_read_only=on`, `ApplicationIntent=ReadOnly`, Mongo `readPreference` plus no write commands issued). (3) Only the compiler's output is ever executed.

### 4.2 Network target validation (SSRF and unauthorized access, on the PC)
- Hostnames are resolved by Core; the connection is made to the resolved IP, which must match the host the owner approved (DNS-rebinding safe).
- Allowed: private LAN ranges and loopback when the owner chose "this PC/LAN", or public addresses when the owner chose "online database". Link-local (`169.254.0.0/16`, `fe80::/10`), multicast and the cloud metadata IP are always refused.
- Allowed ports are the engine defaults plus any port the owner explicitly entered in the wizard.
- TLS is required for public hosts (`verify-full` / `ssl_mode=VERIFY_IDENTITY` / `Encrypt=strict`; Atlas SRV requires TLS). The owner can only downgrade on LAN, with a warning.
- The cloud can never set or change connection targets; they are local-only settings changed through approved proposals (Abdul's flow).

### 4.3 Credentials
Stored in Windows Credential Manager as `Munshi/<shop_id>/<credential_ref>` (DPAPI-backed, machine scope via the service account). Entered only in the desktop app's local wizard, sent from the UI to Core over the local IPC channel, never logged, never in `adapter.json`, never sent to the cloud or a model. Rotation: "Update password" proposal → test → replace. Deletion: removing the adapter deletes the credential.

### 4.4 Schema change handling
On start and every 6 h, Core compares `read_schema()` to `schema_hash`. If mapped tables or columns disappear or change type, it disables the affected datasets, tells the cloud the reduced `datasets` capability (Abdul's mechanism already handles reduced fields), and shows "Your database changed: review mapping". Unmapped additions are ignored.
