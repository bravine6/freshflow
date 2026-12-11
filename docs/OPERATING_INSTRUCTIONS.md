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

# Ingest the real bulk train.parquet/eval.parquet (only works once those
# files are actually retrievable or placed at
# data/raw/<revision>/{train,eval}.parquet -- see .env.example):
.venv/bin/python scripts/run_import.py bulk

# Run the real EXP-001 eligibility/training pipeline against every series
# currently in the database (idempotent; writes a real model_version +
# forecast_run row per candidate/track, honestly ineligible/blocked today):
.venv/bin/python scripts/run_training.py

# Tests (three independent suites, 181 passing as of this build):
.venv/bin/python -m pytest backend/tests/ -q      # 139 -- API, RBAC, workflow
.venv/bin/python -m pytest ml/tests/ -q            # 24  -- features, baselines,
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
- **Registered but not trained:** all 8 model_version rows (M-01 seasonal
  naive, M-02 moving average, M-03 LightGBM, M-04 NHITS, each for both
  EXP-001 tracks S and A) are real rows with a real, specific
  `ineligibility_reason` each. `any_candidate_trained` is `false`. See
  Known gap #1 -- this is the single most consequential gap in this build.

## Known gaps

Disclosed in code at the point each one matters (grep `docs/OPERATING_
INSTRUCTIONS.md` across the repo to find every cross-reference), gathered
here in one place.

1. **No candidate has actually been trained on real bulk data.** Bulk
   retrieval of `train.parquet` / `eval.parquet` from `huggingface.co` is
   network-blocked in the environment this was built in (the sandbox's
   outbound allowlist does not include it). The only real data reachable is
   the 4 rows Step 6 disclosed verbatim (`ml/pipeline/disclosed_sample.py`),
   which span 2 contiguous real days for one series -- nowhere near
   EXP-001's 77-contiguous-day minimum. `scripts/run_training.py` registers
   all 4 candidates x 2 tracks as real rows with this exact reason
   (`ml/artefacts/manifests/exp001_execution_status.json` carries the
   machine-readable version). The LightGBM and NHITS training code itself
   is real and is exercised end-to-end by `ml/tests/test_lightgbm_smoke.py`
   / `test_nhits_smoke.py` against small synthetic numeric fixtures that
   exist solely to prove the pipeline mechanics (quantile objective, direct
   multi-horizon strategy, MQLoss, chronological splits) are wired
   correctly -- those fixtures are never written to the application
   database and never presented as a trained retailer model. **Recovery:**
   supply the two files at `data/raw/<revision>/{train,eval}.parquet` (the
   importer and `.env.example` explain the exact path), or run this
   repository somewhere `huggingface.co` is reachable, then re-run
   `scripts/run_import.py bulk` and `scripts/run_training.py`.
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

- Real imported records (the 4-row disclosed sample, genuinely ingested, not
  generated) do flow through to the interface, including through a real,
  reproducible model-eligibility decision -- which today is honestly
  `ineligible` for every candidate, for a real, specific, displayed reason
  (gap #1). That honest `ineligible`/`blocked` state, not a placeholder
  prediction, is what "flows through" means here.
- Operational ordering (recommendations, approval, export, receiving, waste)
  is implemented as real code and is unavailable end-to-end, in the API and
  in the UI, because its input contract (a recruited retailer, EVD-002) is
  genuinely unsatisfied -- not because a feature flag says so.
- The gaps above are each disclosed at the specific line of code they apply
  to, cross-referenced to this document, and restated here in one place.
  No screen or endpoint claims a capability (a trained model, a stock
  count, a supplier term, a receipt) that does not actually exist behind it.
