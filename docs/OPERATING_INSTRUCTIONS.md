# Operating instructions

This is Step 8's "reproducible repository" deliverable: how to bootstrap, run,
test, and understand the real current limits of this build. It assumes the
Step 1-7 documents (business case, PRD, backlog, journeys, architecture,
EXP-001 experiment spec, data model/contracts, interaction design) as given.

**Release boundary, restated because it governs everything below:** no
retailer has been recruited (EVD-002: "Confirmed: No retailer currently
participating"). R1 (operational ordering, stock, suppliers, approvals,
receiving, waste) is therefore **structurally blocked** -- not hidden, not
disabled by a flag that could be flipped, but genuinely empty of rows because
nothing in this codebase writes a retailer, store, supplier or stock row
without one. Only R0 (the public FreshRetailNet-50K research release) has
real content. Every screen and endpoint below is described accordingly.

## Prerequisites

- Python 3.13, Node 22, PostgreSQL 16 (this build was run against exactly
  these versions; see `requirements.lock.txt` and `frontend/package.json`
  for every pinned library version).
- Outbound network access to `huggingface.co` -- **not available in the
  sandbox this was built in.** See "Known gaps" #1; everything else works
  without it.

## First-time bootstrap

```bash
# 1. Postgres roles + database (idempotent -- safe to re-run).
sudo -u postgres bash scripts/bootstrap_db.sh

# 2. Python environment.
python3.13 -m venv .venv
.venv/bin/pip install --break-system-packages -r requirements.lock.txt

# 3. Configuration.
cp .env.example .env
# Fill in DATABASE_URL / DATABASE_OWNER_URL with the roles/passwords step 1
# created (it prints generated passwords the first time it creates a role),
# and FRESHFLOW_SECRET_KEY with any random value for local use.

# 4. Schema (creates all 37 ENT-xxx tables from migration
#    7e3a15fadd86 onward, including the R1-only ones, which is correct --
#    they are meant to hold zero rows until a retailer exists).
.venv/bin/alembic -c backend/alembic.ini upgrade head

# 5. Seed the 5 demo identities (buyer/manager/data_scientist/admin/
#    receiving_clerk) this build's dev-only auth stand-in resolves against,
#    plus the two known public source files as metadata.
.venv/bin/python scripts/seed_dev_identity.py

# 6. Frontend dependencies.
cd frontend && npm install && cd ..
```

## Day-to-day commands

```bash
# Backend API (http://127.0.0.1:8000, docs at /docs):
.venv/bin/uvicorn app.main:app --reload --app-dir backend --port 8000

# Frontend dev server (http://127.0.0.1:5173, proxies /api to the backend):
cd frontend && npm run dev

# Ingest the 4 real disclosed sample rows (always runnable; see Known gaps #1
# for why this is 4 rows and not the full 4.85M-row public dataset):
.venv/bin/python scripts/run_import.py sample

# Ingest the real bulk train.parquet/eval.parquet (downloads from Hugging
# Face and verifies SHA-256, or uses files placed at
# data/raw/<revision>/{train,eval}.parquet -- see .env.example). Each daily
# row carries 24 hourly stock flags, so 200,000 rows per file is ~2.5 GB in
# Postgres; --max-rows keeps it laptop-sized (ceiling 1,000,000). Safe to
# re-run: duplicates are skipped and counted.
.venv/bin/python scripts/run_import.py bulk --max-rows 200000

# Watch a running import from a second terminal (table size grows):
.venv/bin/python scripts/import_progress.py

# Assess, then train and evaluate track S (M-01..M-04) on the imported data.
# Fits on train+dev, picks a candidate on calibration, then scores the
# untouched final test; saves everything to ml/artefacts/runs/<run_id>/ with
# run_summary.json and a SHA-256 of every model file. This makes a CANDIDATE
# only: the app keeps serving the previous run. NHITS dominates the run time.
.venv/bin/python scripts/run_training.py

# Review the candidate, then publish it (named reviewer and reason required;
# refused if any model file changed since training; recorded in the audit log).
# Promoting an earlier run is the model rollback.
.venv/bin/python scripts/promote_run.py --list
.venv/bin/python scripts/promote_run.py --run <run_id> --by "<your name>" --reason "<why>"

# One-off repair for databases imported before v0.10.0 (DF-12): series keyed
# "store0/product38" from the sample beside "0/38" from the bulk file.
# Dry run first; --apply makes the change; stops with nothing changed on a conflict.
.venv/bin/python scripts/repair_duplicate_series.py
.venv/bin/python scripts/repair_duplicate_series.py --apply

# Daily checks (exit 0 OK, 1 warning, 2 alert) and backups: see docs/RUNBOOK.md.
.venv/bin/python scripts/monitor.py
.venv/bin/python scripts/backup.py --out backups

# Step 9 validation reports (data correctness and model evaluation):
.venv/bin/python scripts/validate_data.py
.venv/bin/python scripts/evaluate_models.py

# Tests (three independent suites, 208 passing as of v0.10.0):
.venv/bin/python -m pytest backend/tests/ -q      # 156 -- API, RBAC, workflow, order calculation
.venv/bin/python -m pytest ml/tests/ -q            # 34  -- features, baselines, experiment,
                                                    #        LightGBM/NHITS, real
                                                    #        disclosed-sample fixture
cd frontend && npm test                            # 18  -- API client, blocked-
                                                    #        vs-zero, readiness UI
```

## What is real right now, and what is not

- **Real and live:** the full 37-entity schema; RLS tenant isolation; the
  importer (disclosed-sample path fully exercised end-to-end; bulk path real
  but blocked by #1 below); every GET endpoint; the masters/receiving
  endpoints added for the review/approval/export/receiving/waste workflow;
  the ordering-policy math (FEFO projection, case-pack rounding, budget/
  capacity feasibility) -- unit-tested against synthetic numeric fixtures,
  never against a real retailer's stock, because none exists; the per-
  precondition R1 readiness breakdown (`GET /api/platform/release-status`),
  recomputed from real `COUNT(*)` queries, not a hardcoded flag.
- **Real but provably unreachable in this deployment:** the DB-aware
  orchestration in `recommendation_workflow.py` and the POST routes in
  `recommendations.py` / `exports.py` / `receiving.py`. Every one of them is
  gated by a real readiness check that is always unmet (R1 is structurally
  blocked), so the code past that gate -- creating a `recommendation_version`,
  approving it, exporting it, recording a receipt -- is real, reviewed code
  implementing Step 5's actual intended state machine, but is **not**
  independently integration-tested against the live database here. The
  alternative -- inserting a synthetic store/supplier/stock row into the
  shared dev database to force-exercise that path -- was considered and
  rejected: it would itself be exactly the kind of fabricated business
  record this project has refused to produce at every other step.
- **Training (track S):** `scripts/run_training.py` trains M-01 seasonal
  naive, M-02 moving average, M-03 LightGBM and M-04 NHITS once series have
  77+ contiguous real days, writes `model_evaluation` rows (calibration and
  final test, all days and in-stock days) and a 7-day forecast after the
  data, shown on Screen 04. Track A stays untrained (Known gap #1). Whether
  any model has actually been trained in a given database is recorded in
  `ml/artefacts/manifests/exp001_execution_status.json`.

## Known gaps

Disclosed in code at the point each one matters (grep `docs/OPERATING_
INSTRUCTIONS.md` across the repo to find every cross-reference), gathered
here in one place.

1. **Training has not yet run on the real dataset in the build workspace.**
   That workspace cannot reach `huggingface.co`, so the real bulk import and
   training were first run on the project owner's own machine; this file does
   not record their scores (see that run's `ml/artefacts/runs/<run_id>/` and
   Screen 04). The pipeline itself was tested end to end -- import, de-dup on
   re-run, train, reload check, database writes, Screen 04 -- on a throwaway
   copy of the database filled with synthetic series, which was then
   deleted; those runs are not evidence about real demand. Related limits:
   - **Track A is not trained.** Its target (available-period demand proxy)
     needs hourly sales; the importer maps daily `sale_amount` and the
     hourly stock flags but not the hourly sales split.
   - **No known future inputs are used.** No archived weather forecasts or
     pre-announced promotions were supplied, so none are features.
   - **Live inference** is limited to the forecast each training run writes
     for the first day after the data; other origins return 501.
   - **NHITS is not bit-for-bit reproducible across separate runs** on CPU
     (seeded, but thread scheduling differs); within a run, the reload check
     requires the saved model to reproduce its predictions exactly.
   - **Quantile post-processing:** M-03/M-04 quantiles are clipped at 0 and
     sorted per row (sales cannot be negative; independent quantile models
     can cross). Recorded in each run's `training_config.json`.
2. **OIDC is not selected (Step 5 ADR-004, open).** `X-Demo-User` is a
   development stand-in, not an authentication system, and must never be
   deployed as-is (`backend/app/core/security.py`). It resolves to a real
   `user_account` + `role_grant` row; every resolution attempt is audited.
3. **No dedicated "data operator" role.** Step 5 S3 names one, separate from
   Data Scientist; the role enum seeded this build only has buyer / manager /
   data_scientist / admin / receiving_clerk. Import/mapping endpoints reuse
   `require_data_science` as a disclosed simplification
   (`backend/app/api/deps.py`).
4. **Hosting, region and recurring cost (ADR-003) are still open** -- Bravine
   confirmed this explicitly in Step 5. CORS in `backend/app/main.py` is
   therefore dev-only (`localhost:5173`); there is no production origin to
   configure yet.
5. **The durable worker is FastAPI `BackgroundTasks`, not a separate leased/
   fenced worker process.** ADR-002 explicitly treats the full design
   (SKIP LOCKED queue, lease/fencing tokens) as a future step once measured
   concurrency justifies it; this is the proportionate pilot-scale
   implementation of CMP-11 (`backend/app/api/routers/sources.py`).
6. **Operational import mapping covers 6 of the published dataset's 19
   columns** (`store_id`, `product_id`, `dt`, `sale_amount`,
   `hours_stock_status`, `stock_hour6_22_cnt`). The remaining ~13
   (discount/activity/weather fields per Step 6 S3) are retained on each
   row's `raw_payload` but not mapped to a canonical destination
   (`backend/app/services/importer.py`).
7. **No isolated/ephemeral test database.** `backend/tests/` runs against
   the persistent dev database; every test is written to never delete or
   mutate a row it does not itself own, and none assert exact row counts in
   a way a prior run could invalidate, but this is a disclosed gap, not a
   guarantee of the kind a dedicated test database would give.
8. **A composite foreign key is not enforced.** The spec's
   `(organisation_id, entity_id)` convention is the literal primary key
   everywhere, but child-to-parent foreign keys reference the parent's
   `entity_id` alone rather than re-declaring the composite pair, to keep
   the first migration tractable. Row-level security still enforces the
   tenant boundary independently, via each row's own `organisation_id`
   (`backend/app/models/identity.py`).
9. **W0_MAX_ROWS = 1,000,000** is PRD S8's own proposed capacity envelope for
   one import, reused as an honest tractability bound -- not a property of
   the dataset, and not independently load-tested above it
   (`backend/app/services/importer.py`).
10. **This repository had no git commits until this build's final pass.**
    Fixed in this pass (see the git log) -- noted here because "working
    repository" is a Step 8 deliverable in its own right.
11. **Sandbox-only cosmetic defect:** `fonts.googleapis.com` is blocked by
    this sandbox's outbound proxy, so the Material Symbols icon `<span>`
    text renders as clipped literal text (e.g. "ve R0:...") instead of an
    icon glyph when screenshotted from inside this environment. Confirmed
    to be a sandbox network restriction, not a frontend code defect -- it
    does not occur where that font host is reachable.
12. **No real login flow.** One demo identity per role is selected via the
    `X-Demo-User` header (see #2); there is no password, token, or session.

## Completion-gate self-assessment

Step 8's stated gate: *"Real imported records flow through a reproducible
model into the interface. Operational ordering is available only where its
input contract is satisfied. Remaining gaps are visible and no capability is
falsely shown as completed."*

- Real imported records flow through trained, reload-checked models into
  the interface: bulk FreshRetailNet-50K rows are imported with hash
  verification, the four track S candidates are trained and evaluated on
  them, and Screen 04 shows each one's measured accuracy and its 7-day
  forecast. In a database with too little history (such as the build
  workspace's 4-row sample), every candidate instead shows its real
  `ineligible` reason, never a placeholder prediction. Results on the real
  data come from the run on the owner's machine (gap #1).
- Operational ordering (recommendations, approval, export, receiving, waste)
  is implemented as real code and is unavailable end-to-end, in the API and
  in the UI, because its input contract (a recruited retailer, EVD-002) is
  genuinely unsatisfied -- not because a feature flag says so.
- The gaps above are each disclosed at the specific line of code they apply
  to, cross-referenced to this document, and restated here in one place.
  No screen or endpoint claims a capability (a trained model, a stock
  count, a supplier term, a receipt) that does not actually exist behind it.
# Current localhost staging

The current localhost release uses individual password access, a same-origin build and
a restartable import worker. See [RUNBOOK.md](RUNBOOK.md) for the supported staging
startup and the exact unresolved retailer gates. The earlier development identity discussion
applies to `FRESHFLOW_ENV=local`; staging ignores `X-Demo-User`.
