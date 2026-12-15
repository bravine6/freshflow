# FreshFlow localhost runbook — v0.10.1-rc1

Prepared 15 December 2026 (Australia/Sydney). Target: the owner's Windows computer, **localhost only**. No hosting provider, cloud deployment or paid service is required.

This release is R0 public-data research. Retailer shadow operation and ordering remain blocked. The tests and recovery drill below ran in an isolated PostgreSQL 16/Linux environment; they do not mean the service has already started on the owner's Windows PC.

## 1. Release and scope

- Base: `6dcae1ed97a1db8be00243d73628a5894bf3bd52`, including the preceding Step 10 work.
- Candidate branch: `step10-localhost`. Use the commit recorded in the accompanying evidence report.
- Migration head: `d102a4f60c01`. It adds trained-model identity protection and a read-only schema-version grant. It does not delete observations or retrain models.
- Source: Dingdong-Inc/FreshRetailNet-50K, revision `c374e85975c82816c495acfa904cc55ab14a47d3`, CC BY 4.0. Quantities remain on the published normalised scale.
- Training saves candidates; publication requires an active Data Scientist/Admin account and a reason. Older version identities, forecasts and artefacts are retained.
- Policy changes are separate: decimal pack rounding, explicit freshness blocking, finite/non-negative inputs and duplicate-identity refusal. A physical-unit retailer order assembler, CSV retailer ingestion, receipt/waste persistence and accepted retailer policies remain pending.
- No new model architecture or claim of improved predictive performance is included. The legacy selection/early-stopping protocol still needs review (DF-011); previously exposed holdouts are not new untouched trials.

## 2. Start on Windows

Use the existing Python 3.13 virtual environment and PostgreSQL installation. Run commands from the `freshflow` folder.

Obtain the candidate:

```powershell
git fetch origin
git switch --track origin/step10-localhost
```

If that local branch already exists, use `git switch step10-localhost` and `git pull`.

Stop the existing API/worker and let an active import finish before maintenance. Back up the current database **before migration**:

```powershell
.venv\Scripts\python.exe scripts\recovery.py backup --env-file .env
```

This prompts for a PostgreSQL recovery account password unless a read-only backup URL is configured. Passwords are not passed on the command line. If PostgreSQL tools are not found, set `PG_BIN` to the actual installation's `bin` folder; the client tools must support the server version. A backup failure must be resolved before migration.

Configure an individual localhost login, then migrate/build/check/start:

```powershell
.venv\Scripts\python.exe scripts\local_staging.py setup
.venv\Scripts\python.exe scripts\local_staging.py migrate
.venv\Scripts\python.exe scripts\local_staging.py build
.venv\Scripts\python.exe scripts\local_staging.py check
.venv\Scripts\python.exe scripts\local_staging.py serve
```

Open **http://localhost:8000** and enter the username/password chosen during setup. The service binds to `127.0.0.1`. The frontend and API share that address. The individual administrator can access the Data Scientist screens, including **04 Forecast History & Baseline**. Staging has no demo-role selector. `X-Demo-User` cannot change the authenticated staging identity.

Setup preserves `.env` and writes private `.env.staging` and `.staging/accounts.json`. It uses the database in the configured URLs. It does not import or generate business records, retrain models or seed a retailer catalogue. A new database has no business records until genuine source records are explicitly imported. Do not run the development demo bootstrap as a staging access setup.

Ctrl+C stops the API and its worker. Restart with the same `serve` command. Port 8000 can be changed with `--port`; keep loopback binding.

## 3. Configuration and versions

| Setting/file | Meaning |
| --- | --- |
| `.env.staging` | Local staging environment; never commit credentials |
| `DATABASE_URL` | Non-superuser runtime role with forced tenant RLS |
| `DATABASE_OWNER_URL` | Migration account; never an API identity |
| `DATABASE_BACKUP_URL` | Optional read-only BYPASSRLS backup account from the bootstrap |
| `FRESHFLOW_ENV=staging` | Individual password authentication, loopback host checks, cross-origin write refusal |
| `FRESHFLOW_ACCOUNTS_FILE` | PBKDF2 password hashes, outside source control |
| `FRESHFLOW_ORGANISATION_ID` | Actual authorised workspace |
| `FRESHFLOW_STATIC_DIR` | Built frontend path, set by setup |
| `FRESHFLOW_IMPORT_MAX_ROWS` | Explicit research import bound, 1–1,000,000 per file; default 1,000,000 |
| `ml/artefacts/runs/<run_id>` | Versioned model files, source/split/config manifests, predictions and hashes |
| `config/monitoring_thresholds.json` | PROPOSED research limits; retailer limits are not agreed |

The build command records the staging build checksum. Startup checks the build and schema revision. Review source/model/execution manifests together; a model name alone is not a version.

## 4. Jobs, restart and monitoring

The API persists import references as QUEUED. The separate worker processes them; staging does not run heavy imports inside the API response process. A session-level PostgreSQL lock prevents a second worker from running the same batch. Interrupted transactions roll back; the next worker can resume queued/processing work. Failed jobs require an explicit retry.

`serve` starts the worker (60-second poll interval). For a manual/scheduled invocation:

```powershell
.venv\Scripts\python.exe scripts\run_import_jobs.py --once
.venv\Scripts\python.exe scripts\local_staging.py monitor
```

Use **Retry failed import** on the import screen after correcting the failure. Completed references replay their results. Extending an earlier bounded import is an explicit operator action, not an automatic retry. Existing completed imports and trained artefacts do not need re-importing/retraining merely to start staging.

No Windows Task Scheduler task has been installed by this work. Monitoring and backups are manual until the owner configures a schedule. The only background loop started by `serve` is the import worker. Candidate training and model publication are not scheduled automatically.

| Check | Actual behaviour / action |
| --- | --- |
| `GET /healthz` | Process liveness; no business records |
| `GET /readyz` | Database/schema reachable; 503 on failure |
| `/api/health/pipeline` | Authenticated pipeline facts |
| `logs/api.log` | API, access and authentication-denial logs |
| `logs/worker.log` | Worker execution and failure details |
| `ml/artefacts/monitoring/` | Timestamped research monitoring reports |
| Worker exit 1 | At least one attempted import failed; inspect logs and retry explicitly |
| Monitor exit 0/1/2 | OK / warning / alert under the configured proposed thresholds |

Research freshness uses the static public-data context. Pilot freshness, stock reconciliation, overrides, waste/costs and observed availability require real retailer records. Alert delivery recipients are not configured; current alerts are console/log output. Before a pilot, appoint the daily decision/incident owner and configure agreed delivery channels. No messages to a retailer or supplier have been sent.

## 5. Duplicate-key repair

For a database created before the canonical series-key fix, inspect first:

```powershell
.venv\Scripts\python.exe scripts\repair_duplicate_series.py
```

After a verified backup, apply and retest:

```powershell
.venv\Scripts\python.exe scripts\repair_duplicate_series.py --apply
.venv\Scripts\python.exe scripts\validate_data.py
```

Repair compares stored values exactly, respects dataset boundaries and refuses conflicting values or linked forecast/availability records requiring a more careful migration. It never deletes forecast values. V06b on the owner's database remains open until this execution/retest is supplied; a code fix alone does not repair that database.

## 6. Models and rollback

Candidate generation is separate from publication. Training does not automatically replace the currently published version.

```powershell
.venv\Scripts\python.exe scripts\promote_run.py --list
.venv\Scripts\python.exe scripts\promote_run.py --run RUN_ID --by YOUR_STAGING_USERNAME --reason "Reviewed R0 candidate"
```

The reviewer must resolve to an active Data Scientist/Admin in the same workspace. Hashes cover model files, forecasts, evaluation and source manifests. Legacy runs without the required manifests are refused for new publication; retain their original evidence and validate them rather than manufacturing missing provenance.

Rollback an already registered version with:

```powershell
.venv\Scripts\python.exe scripts\publish_model.py --version EARLIER_VERSION_UUID --actor YOUR_STAGING_USERNAME --reason "Rollback: documented issue"
```

This restores the earlier publication choice and audits the change; it does not rewrite that version's configuration or forecast values. R0 publication is not retailer eligibility. Drift starts investigation/candidate validation and does not automatically promote a model. A baseline can be used only when its own inputs and context remain eligible.

## 7. Database/application recovery

Backups use one exported database snapshot and include trained run artefacts plus file checksums. Raw Parquet files are managed separately against their source SHA-256 values. Keep account/config secrets separately in the owner's approved private backup location.

Exercise a restore into a **new** database, never the working one:

```powershell
.venv\Scripts\python.exe scripts\recovery.py restore-check --backup backups\BACKUP_FOLDER --target freshflow_restore
```

The target must end in `_restore`, differ from the working database and not already exist. The check verifies backup-file integrity, all public-table counts, sales/stockout/forecast totals and source-file hashes. A failed comparison stops the procedure. Review and test the restored application before changing any working database URL.

Application rollback: stop API/worker, preserve the current backup, check out the previously recorded source revision in a separate checkout, restore its compatible database backup into a new database and point that checkout to it. Keep the current database untouched for investigation. Do not assume an older code version understands a newer schema. The new model-identity trigger can be downgraded to `c7d1e2f3a4b5` only as a controlled offline maintenance step; restoring the matched backup is the preferred recovery path.

## 8. Pilot gate and costs

**Pending/Blocked:** retailer agreement, authorised live records, complete physical-unit and freshness contracts, supplier constraints, order assembler, receipt/waste persistence, complete retailer CSV workflow, model protocol review, approval/export process acceptance, named daily decision/incident owner, alert recipients and actual retailer UAT.

The pilot records template is intentionally empty. Select duration after confirming supplier cycles, lead times, usable-life windows and required observation coverage. No completed shadow period is asserted. Shadow decisions must be recorded independently before showing recommendations; shadow output must not change procurement. Move to manager review only after the gates pass. Automatic supplier submission is outside this release.

Stop recommendations for stale critical inputs, mapping/unit defects, unreliable stock or freshness, failed reconciliation, degraded eligible model performance, policy defects or unresolved supplier constraints. Where no eligible baseline exists, block recommendations and use the retailer's existing process.

No external hosting was provisioned or paid for by this work. Hardware, electricity and operator time were not measured; no retailer savings, fill-rate improvement or ordering benefit is claimed. A cloud budget is unnecessary for the chosen localhost target.
