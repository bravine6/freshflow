# FreshFlow deployment runbook (release v0.10.0)

This runbook covers staging and a future pilot. Everything marked **Exercised** was
run on 15 Dec 2026 against a staging database (`freshflow_staging`, PostgreSQL 16,
one Linux host). Everything marked **Pending** has not happened yet.

> A working staging deployment does not show that FreshFlow is ready for operational use.
> Operational use needs three things that do not exist today: a participating retailer,
> complete store inputs (stock, receipts, suppliers, freshness), and a **named person**
> who is responsible for daily ordering decisions and for incidents.

## 0. Release status at a glance

| Item | Status |
|---|---|
| Release mode | **R0 research only** (public FreshRetailNet-50K data). R1 ordering stays blocked: no retailer (EVD-002). |
| Hosting | **Not chosen** (ADR-003 open). Staging was rehearsed on a single local host, not in the cloud. |
| Identity provider | **Not chosen** (ADR-004 open). The `X-Demo-User` stand-in works for local and staging, and is **refused** when `FRESHFLOW_ENV=production` (HTTP 503). |
| Shadow operation / manager-reviewed ordering | **Pending**: needs a retailer agreement, real store records and a named responsible person. |
| Infrastructure cost to date | **0**. No hosting has been bought. |

## 1. Versions

| What | Version |
|---|---|
| Source | git tag `v0.10.0` on `master`, https://github.com/bravine6/freshflow |
| Previous release (rollback target) | commit `90ab674` (Step 9) |
| Database migration head | `c7d1e2f3a4b5` (6 migrations, starting from `7e3a15fadd86`) |
| Public data | `Dingdong-Inc/FreshRetailNet-50K` at revision `c374e85975c82816c495acfa904cc55ab14a47d3`, SHA-256 checked on import |
| Models | Track S candidates M-01 seasonal naive, M-02 moving average, M-03 LightGBM, M-04 NHITS (EXP-001). Which run is live is recorded in the database (`python scripts/promote_run.py --list`). Track A stays blocked (`no_availability_data`). |

## 2. Environment configuration

The settings go in `.env` at the repository root. Never commit it. The template is `.env.example`.

| Variable | Purpose | Staging value used |
|---|---|---|
| `DATABASE_URL` | App role `freshflow_app`. It is not a superuser, and row-level security applies to it. | `…/freshflow_staging` |
| `DATABASE_OWNER_URL` | Migration role `freshflow_owner`. Used only by alembic and admin scripts. | `…/freshflow_staging` |
| `DATABASE_BACKUP_URL` | Read-only backup role `freshflow_backup` (BYPASSRLS + `pg_read_all_data`, no write rights) | `…/freshflow_staging` |
| `FRESHFLOW_ENV` | `local`, `staging` or `production`. In `production` the demo sign-in is refused. | `staging` |
| `FRESHFLOW_SECRET_KEY` | Random value. Each environment gets its own. | (secret) |
| `FRESHFLOW_STATIC_DIR` | Absolute path to `frontend/dist`. When set, the API serves the interface on the same address. | `<repo>/frontend/dist` |
| `FRESHFLOW_ALLOWED_ORIGINS` | Comma-separated browser origins allowed by CORS | `http://127.0.0.1:8100` |
| `HF_DATASET_REPO`, `HF_DATASET_REVISION` | Public source, pinned | as in `.env.example` |
| `PG_BIN` | Folder holding `pg_dump`/`pg_restore` if they are not on PATH | – |

## 3. First deployment (empty database) — Exercised

```bash
# 1. Roles (idempotent; prints a password only when it creates a role)
sudo -u postgres bash scripts/bootstrap_db.sh            # Linux/macOS
#   or: psql -U postgres -v owner_pw=… -v app_pw=… -v backup_pw=… -f scripts/bootstrap_db.sql
# 2. Database for this environment
sudo -u postgres createdb -O freshflow_owner freshflow_staging
sudo -u postgres psql -d freshflow_staging -c "GRANT USAGE ON SCHEMA public TO freshflow_app" \
     -c "GRANT USAGE, CREATE ON SCHEMA public TO freshflow_authresolver"
# 3. Code and dependencies at the release tag
git checkout v0.10.0
python3.13 -m venv .venv && .venv/bin/pip install -e backend -e ml
(cd frontend && npm ci && npm run build)
# 4. Schema (the same migrations as every other environment)
.venv/bin/alembic -c backend/alembic.ini upgrade head
```

**Empty-database rule.** After step 4 the database must hold **0 rows**. Check with `python scripts/backup.py --out <dir>`, which prints the total row count. There is no seed catalogue and no example data.

Staging evidence:
- After migrations: 0 rows.
- After access setup (section 6): 14 rows (1 organisation, 5 users, 5 role grants, 1 source dataset, 2 source files).
- After the genuine sample import: 20 rows (+1 import batch, 1 series, 4 sales observations).

## 4. Starting the service — Exercised

```bash
.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8100 \
    >> logs/api.log 2>&1
```

- Run it without `--reload`.
- Put it behind a reverse proxy with TLS when it is hosted. The proxy is part of the hosting decision (ADR-003).
- On a host, run it under systemd or a Windows service so that it restarts if it stops.

## 5. Health checks — Exercised

| Endpoint | Meaning | Staging result |
|---|---|---|
| `GET /api/health/live` | The process is up | 200 |
| `GET /api/health/ready` | The database is reachable | 200 `{"ready":true,"database":"ok"}` |
| `GET /api/health/pipeline` | State of the last import and training | 200 |
| `GET /` , `/forecasts`, `/onboarding` | Interface served (with `FRESHFLOW_STATIC_DIR`) | 200 |
| `GET /api/<unknown>` / missing asset | Must be a 404, not the app page | 404 |

## 6. Access setup — Exercised (demo identities only)

`python scripts/seed_dev_identity.py` creates one organisation and five demo users, each with one role:
- buyer
- manager
- data scientist
- admin
- receiving clerk

All of them use the domain `@freshflow.local`.

- These are stand-ins for staging. Do not create them in production. The production setting refuses the demo header in any case.
- For a pilot, a real identity provider must be chosen and wired (ADR-004) before any retailer user signs in. Each real user gets only the role their job needs.
- Row-level security is FORCED on every tenant table. The app role can only see its own organisation's rows, and so can the owner role. Only the backup role reads everything, and it has no write rights.

## 7. Batch schedule

All jobs run from the repository root with the virtual environment. Times are local to the store. The pilot will set the real times from the supplier order cut-offs.

| Job | Command | When | Research mode today |
|---|---|---|---|
| Import new records | `python scripts/run_import.py bulk` (R0). R1 store feeds: **pending** a retailer. | daily, before the forecast | manual |
| Monitor | `python scripts/monitor.py` (exit 0 OK, 1 warn, 2 alert) | daily after import, and after every training run | manual |
| Backup | `python scripts/backup.py --out backups` | daily, before import; keep 14 | manual |
| Retrain (candidate only) | `python scripts/run_training.py` | weekly, or when the monitor reports drift | manual |
| Promotion | `python scripts/promote_run.py --run <id> --by "<name>" --reason "<why>"` | **only after review by the Data Scientist.** Never scheduled. | manual |

Example cron lines for a Linux host (adjust paths):

```cron
30 4 * * *  cd /srv/freshflow && .venv/bin/python scripts/backup.py --out backups >> logs/backup.log 2>&1
0  5 * * *  cd /srv/freshflow && .venv/bin/python scripts/run_import.py bulk >> logs/import.log 2>&1
30 5 * * *  cd /srv/freshflow && .venv/bin/python scripts/monitor.py >> logs/monitor.log 2>&1 || ./notify_on_call.sh
0  6 * * 1  cd /srv/freshflow && .venv/bin/python scripts/run_training.py >> logs/training.log 2>&1
```

On Windows, use Task Scheduler with the same commands. The program is `.venv\Scripts\python.exe` and the "Start in" folder is the repository.

**Retraining never changes what is served.** `run_training.py` saves a candidate run under `ml/artefacts/runs/<run_id>/` with `run_summary.json` and the SHA-256 of every model file. It prints "NOT promoted", and the app keeps serving the previous run. Drift alone does not justify promotion.

## 8. Monitoring and alerts

`scripts/monitor.py` reads `config/monitoring_thresholds.json`. It writes `ml/artefacts/monitoring/monitor_<time>.json` and returns an exit code: 2 means alert, 1 means warning.

| Check | Limit (proposed) | Status today |
|---|---|---|
| Data freshness (latest record, latest import) | ≤ 1 day | INFO in research mode (public data is from 2024) |
| Failed imports, last 7 days | 0 | runs |
| Rejected / missing-field row share in latest import | ≤ 1% | runs |
| Model served, age of served run | a model is served, run ≤ 28 days old | runs |
| Forecast bias on new actuals (normalised) | abs ≤ 0.15 | runs once new actuals arrive |
| 80% interval coverage on new actuals | ≥ 70% | runs once new actuals arrive |
| Drift (last 28 days mean vs training) | ≤ 50% change; ≤ 20% of series drifted | runs |
| Unknown products (not in the served run) | 0 | runs |
| Failed forecast runs | 0 | runs |
| Stock reconciliation differences, override rate, waste records, observed availability | to be agreed | **BLOCKED**: no retailer |

The limits are **proposals**. The pilot sets the real limits with the retailer from its own evidence, and the file must record who agreed them and when.

**Alert recipients: Pending.** No one has been named yet. Before a pilot, name:
1. the store's responsible person for daily ordering decisions;
2. an on-call contact for incidents (data or application);
3. the Data Scientist who reviews model alerts and promotions.

Until then, alerts are only in the log and the monitoring JSON.

## 9. Log locations

| Log | Where |
|---|---|
| API | standard output of uvicorn. Staging: `logs/api.log` (rehearsal: `/tmp/val/logs/staging-api.log`) |
| Import, training, monitor, backup | the job's redirected output, `logs/<job>.log` |
| Import batches and failures | database: `import_batch` (status, rejected counts) |
| Training runs | `ml/artefacts/runs/<run_id>/` (`run_summary.json`, forecasts, models), and `forecast_run` / `model_evaluation` in the database |
| Monitoring results | `ml/artefacts/monitoring/monitor_<time>.json` |
| Promotions and other audited actions | database: `audit_record` (`action_code = 'model.promote_run'`), plus `model_version.config.promotions` |

## 10. Job failure and restart — Exercised

- **A failed import** leaves an `import_batch` with `status = failed` and the reason. No partial rows remain, because the batch is rolled back.
- **To restart:** fix the cause, then run the same command again. The importer reuses the failed batch and skips rows already stored. It is safe to repeat.
- **Staging evidence.** A bulk import with the network blocked was recorded as failed (ProxyError). Running it again reused the same batch and failed again cleanly. The monitor then raised an ALERT for failed imports and exited with code 2.
- **A failed training run** changes nothing that is served. Fix the cause and run it again.

## 11. Backup and restore test — Exercised

```bash
python scripts/backup.py --out backups
#  -> backups/<time>/freshflow.dump (pg_dump custom format, ownership kept),
#     artefacts.zip (ml/artefacts/runs), manifest.json (code version, migration head, row counts)

# Restore test into a NEW empty database (never over the live one):
sudo -u postgres createdb -O freshflow_owner freshflow_restore_test
sudo -u postgres psql -d freshflow_restore_test -c "GRANT USAGE ON SCHEMA public TO freshflow_app" \
     -c "GRANT USAGE, CREATE ON SCHEMA public TO freshflow_authresolver"
pg_restore -h localhost -U freshflow_owner -d freshflow_restore_test backups/<time>/freshflow.dump
# point the three DATABASE_* URLs at freshflow_restore_test, then:
python scripts/backup.py --verify backups/<time>      # must print RESTORE VERIFIED
unzip backups/<time>/artefacts.zip -d ml/artefacts/runs   # only when restoring a host
```

What the staging test showed:
- 29 rows across 37 tables at migration `c7d1e2f3a4b5`. The restored copy showed "tables compared: 37; differing: none" and "RESTORE VERIFIED".
- Row-level security was still forced after the restore.
- The API ran against the restored copy: it was ready, and it served the real series to the data scientist.

**Two defects were found and fixed during this test:**
1. `pg_dump` as the owner fails, because forced row-level security binds the owner too. The fix is the read-only `freshflow_backup` role.
2. A dump taken with `--no-owner` restores, but sign-in then fails, because the sign-in function loses its owner. Dumps now keep ownership.

Repeat the restore test monthly, and after any change to backups or migrations.

## 12. Application rollback — Exercised

1. Stop the service.
2. Check out the previous release: `git checkout 90ab674`, or `git worktree add ../freshflow-prev 90ab674`.
3. Copy `.env` into that folder. A fresh checkout has none, and the service will not start without `FRESHFLOW_SECRET_KEY`.
4. Start it and check the health endpoints.

Staging evidence: release `90ab674` ran against the Step 10 database and was ready and served series. Switching back to `v0.10.0` was also healthy.

Notes:
- `90ab674` does not serve the interface itself. With it, serve `frontend/dist` separately, or use the Vite server.
- **If the rollback crosses a migration**, first take a backup, then run `alembic downgrade <revision>` with the owner URL. Staging evidence: `downgrade -1` and `upgrade head` both kept all 29 rows, and the constraint was restored to its v0.10.0 form.
- v0.10.0 added no migration, so rolling back to `90ab674` needs no downgrade.

## 13. Model rollback — Exercised (on synthetic data in a throwaway database)

```bash
python scripts/promote_run.py --list                      # live run and candidates
python scripts/promote_run.py --run <earlier_run_id> --by "<name>" --reason "rollback: <why>"
```

Promoting an earlier run is the rollback.

Each promotion:
- checks the SHA-256 of every saved model file and refuses if any has changed;
- refuses if the reviewer's name or the reason is empty;
- records the change in the audit log.

Exercised with promote run 1, promote run 2, then roll back to run 1, and with a tampered file (refused). The data was synthetic and the database was then deleted. That test shows the mechanics only, not model quality.

**Pending on real data:** the user's existing run `20261215T035304Z` predates promotion, so it cannot be promoted. Train a new run on real data, review it, promote it, then rehearse the rollback.

If no promoted run is valid, set nothing live. The app then shows forecasts as blocked ("no trained model").

## 14. Stop and rollback conditions

Stop recommendations (the app shows "blocked" and the store orders its usual way) when any of these is true:

| Condition | Detected by | Action |
|---|---|---|
| Stale critical inputs (sales, stock, receipts older than the agreed limit) | monitor freshness; order calculation `stale_input` | block; fix the feed; re-import |
| Broken unit mapping | order calculation `unit_mismatch`; import rejects | block the affected products; fix the mapping |
| Unreliable stock or freshness records (reconciliation difference over the limit, unknown freshness) | monitor reconciliation (R1); `unknown_freshness` | block the affected products |
| Model degradation (bias or coverage outside limits on new actuals; drift alert) | monitor | review by the Data Scientist; roll back the model (section 13) or block; **never auto-promote** a retrain |
| Policy error (wrong quantity found in review or a test) | manager review; tests | roll back the application (section 12); block until fixed |
| Unresolved supplier constraint (pack size conflict, lead time shortfall, missed receipt) | order flags `pack_conflict`, `lead_time_shortfall`, `overdue_receipt` | manager decides; recommendation is shown as flagged, not final |

**Fallback.** A baseline model (M-01 or M-02) may serve only if its own inputs are current and it has a valid, promoted eligibility on the same data. Otherwise block. FreshFlow never submits orders to suppliers. The first release only supports the manager's own approval and export.

## 15. Shadow operation and manager-reviewed ordering — Pending

These cannot start until there is:
1. a signed retailer pilot agreement;
2. authorised store data feeds (sales, stock counts, receipts, waste with reasons, supplier lead times and pack sizes);
3. a named responsible person.

**Planned design.**

- **Shadow phase.** For each order cycle, log:
  - the input snapshot (import batch IDs);
  - the forecast and recommendation, with their version;
  - the manager's own independent order, entered before they see the recommendation;
  - the actual outcome: receipts, sales, waste and availability.

  Recommendations do **not** change procurement in this phase.
- **Length of the shadow phase.** Agree it with the retailer from their supplier cycles. The working proposal is at least 8 order cycles per supplier, or at least 6 weeks, whichever is longer, so that each weekday is seen several times. Record the agreed length and the reason before starting. Report it as planned, not as done, until it has actually run.
- **Manager-reviewed ordering.** This starts only when three gates are met:
  1. data contracts are met for 2 consecutive weeks;
  2. the model is eligible on that store's data;
  3. the operational readiness gate is signed by the responsible person.

  The manager approves or overrides every line. An override needs a reason, and both reason and version are kept. Export goes to the store's existing ordering process. There is no automatic supplier submission.

## 16. Costs

| | Amount | Basis |
|---|---|---|
| **Actual infrastructure cost to date** | **0** | No hosting bought. Staging rehearsed on an existing machine. |
| **Estimated budget (proposal, not quoted)** | to be priced after ADR-003 | Sizing for one store: 1 small VM (2 vCPU, 4–8 GB RAM) for the API and jobs; managed PostgreSQL 16 with about 20 GB storage and daily backups; about 50 GB object storage for backups and model files; TLS certificate (free); identity provider (ADR-004). Training NHITS on CPU takes minutes for one store; no GPU is needed. |

Get real quotes for these items from the chosen provider before the pilot, and record them here as actual costs once paid.
