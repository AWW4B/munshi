# 11: Testing, acceptance, migration, deployment

## 1. Test strategy
| Level | Scope | Tooling | Runs |
|---|---|---|---|
| Unit | Protocol, compiler, adapters, policy broker, entitlements, crypto wrappers, redaction | pytest | Every PR |
| Integration (cloud) | API with PostgreSQL + Redis service containers, fake providers (`FakeLLM`, `FakeHttp`), fake Core | pytest + GitHub service containers | Every PR |
| Integration (Core) | Adapters against Docker MySQL, PostgreSQL, SQL Server, MongoDB; SQLite/NexoPOS copy | pytest + docker compose | Every PR touching `core/` |
| Security | `06` §9 suite, route inventory, gitleaks, dependency audits | pytest, CI tools | Every PR |
| AI quality | Offline evals (72+ cases, extended with WhatsApp phrasing and Punjabi/Pashto), memory and compaction evals | `python -m munshi_cloud eval` | Every PR (offline); nightly live run in staging |
| Performance | `bench` (pipeline overhead), relay round trip, 200 concurrent asks against staging | `bench`, k6 | Before each release |
| End to end | Desktop installer on a clean Windows VM + Android phone + staging cloud: pair, ask by voice, strict approval from phone, trusted grant, revoke device, PC offline | Manual checklist, scripted where possible (Appium later) | Each release |
| Usability | `08` §8 | Moderated sessions | M10.1 and M10.5 |

**Validation commands:**
```
python -m pytest -q                                   # whole suite (SQLite)
MUNSHI_DATABASE_URL=postgresql://... python -m pytest -q
python -m munshi_cloud eval --mode offline
python -m munshi_cloud bench
gitleaks detect --no-banner && pip-audit
cd apps/desktop && npx tauri build                    # Windows runner
cd apps/mobile/android && ./gradlew test bundleRelease
```

## 2. Measurable acceptance (product level)
| Area | Criterion |
|---|---|
| Device trust | 100% of the impersonation tests in `06` §9 rejected; revocation effective in ≤ 30 s |
| Relay | p95 cloud overhead for a relayed catalogue question ≤ 300 ms excluding model and Core DB time (measured in staging) |
| Approvals | A strict approval from a locked phone completes within the 60 s window in ≥ 95% of 50 trials over 4G |
| Trusted grant | Out-of-scope specs refused 100%; auto-suspend triggers on each rule |
| Data separation | A post-migration scan of Category 1 finds zero rows in operational tables (they no longer exist) |
| Observability | `07` §6 |
| WhatsApp | Voice question answered in the asked language for ur/pa/ps/en on the test number, 20 trials each, ≥ 90% correct language |
| Availability | Monthly API uptime ≥ 99.5% (staging soak 7 days before launch) |
| UX | `08` §8 |

## 3. Migration and cut-over (existing pilot shops)
1. **Before:** Abdul's branch merged (M0.2); Postgres migration rehearsed on a copy (M1.4); a staging environment with the new apps.
2. **Database:** maintenance window (30 min announced). Stop the old process; run `migrate-to-postgres`; verify counts and checksums; start the new API on Postgres. Rollback: start the old SQLite process (the file is untouched).
3. **Devices:** existing agents (protocol 1.0, token auth) keep working against the new cloud on `/agent/ws` (legacy). Each shop installs Munshi Desktop, which enrolls a device and replaces the legacy agent; the legacy agent token is revoked automatically on the first successful 1.1 link. Legacy acceptance ends 60 days after launch.
4. **Shop operational data:** the M4.8 one-time export to the PC, then deletion in the cloud after 7 days.
5. **Users:** existing passwords keep working; owners are asked to verify their phone at the next sign-in; web-console browser sessions keep working until Q-B5 is decided.
6. **Staff and developers:** invited to enrol passkeys in the merged console; the old consoles are removed one release later.

## 4. Deployment
- **Environments:** `dev` (local), `staging` (AWS, small), `production` (AWS). Same images; config differs only through Terraform variables and Secrets Manager.
- **Pipeline:** PR → CI → merge to `main` → build image → deploy to staging → smoke tests (`/healthz`, login, a fake-Core relay, an eval subset) → manual approval → production (ECS rolling deploy, minimum healthy 100%). Migrations run as a separate one-off task before the deploy; they must be backward compatible with the running version (expand, then contract in a later release).
- **Minimal production footprint (to price for Q-B2):** RDS PostgreSQL small burstable instance (single-AZ at launch, Multi-AZ once paying shops exist), ElastiCache smallest node, ECS Fargate 2 API tasks + 1 worker task (0.5 vCPU / 1 GB each), ALB, KMS (4 keys), Secrets Manager (~10 secrets), S3 + CloudFront, CloudWatch, Sentry team plan. Price it in the AWS calculator for the chosen region before provisioning; do not assume figures.
- **Apps:** desktop releases via the Tauri updater feed on CloudFront (staged rollout: 10%, then 50%, then 100% over a week, using the existing rollout idea from the staff console); Android via Play internal → closed → production tracks.

## 5. Monitoring and alerting
| Signal | Alert |
|---|---|
| API 5xx rate > 2% for 5 min; p95 latency > 2 s | Team (email + WhatsApp to on-call) |
| Shops with Core offline > 1 h during business hours | Console list; daily digest |
| Provider error rate > 10% or circuit open | Team |
| Daily AI cost > threshold | Team |
| Security feed: device suspended, refresh reuse, grant suspended, console login from a new IP | Console + email to `ops_admin` |
| Backup job failed (RDS) | Team |
| Desktop crash rate (Sentry) > 1% of sessions | Team |

## 6. Backup and disaster recovery
- **Category 1:** RDS automated backups, PITR 14 days, monthly cross-region snapshot copy; quarterly restore drill into a scratch instance with a row-count check; RPO ≤ 5 min, RTO ≤ 2 h.
- **Category 2 and 3:** customer-controlled (`04` §3.3). Munshi's DR plan for a shop = reinstall, restore from the customer's backup with the recovery key, re-enrol the device.
- **Secrets:** Secrets Manager is regional; the runbook includes re-creating secrets in the DR region from the offline escrow of the Device CA root and release keys.

## 7. Runbooks to write in M11
Key rotation (each secret in `06` §6); compromised device; compromised console account; provider outage (switch model or provider via config); Meta token invalidated for a shop; restore Category 1; roll back a release (ECS previous task definition, Tauri feed pinned to the previous version, Play staged rollout halted).
