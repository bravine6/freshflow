# FreshFlow technical handover (release v0.10.1)

This file is the starting point for anyone taking over FreshFlow. It points to the detailed documents rather than repeating them. Written 15 Dec 2026.

**Release status: R0 research application.** It forecasts from public data. Ordering features (R1) are built and tested, but stay blocked: no retailer takes part, so there is no stock, supplier, freshness or receipt data. Staging has been rehearsed. No pilot has run.

## 1. Responsibilities

| Responsibility | Person | Status |
|---|---|---|
| Product owner / business analyst | Bravine Cheruiyot | Assigned |
| Data Scientist: model review and promotion | Bravine Cheruiyot | Assigned (research release) |
| Developer / maintainer | Bravine Cheruiyot | Assigned (research release) |
| Retailer owner: approves operational use | — | **Unassigned**: no retailer |
| Daily ordering decision owner (store) | — | **Unassigned** |
| Incident response / on-call contact | — | **Unassigned** |
| Data owner for store feeds (POS, stock, suppliers) | — | **Unassigned** |
| Hosting and database administration | — | **Unassigned**: hosting not chosen (ADR-003) |
| Alert recipients | — | **Unassigned** (runbook section 8) |

## 2. Source permissions

- **FreshRetailNet-50K** (publisher Dingdong-Inc, Hugging Face), licence **CC BY 4.0**, pinned at revision `c374e85975c82816c495acfa904cc55ab14a47d3`.
- **Attribution** must name the dataset and publisher, link the licence (https://creativecommons.org/licenses/by/4.0/), and state the changes made. The changes are:
  - one daily sales row per store, product and day is stored;
  - the 24 hourly stock flags are stored as availability observations;
  - no values are rescaled and no identifiers are renamed.
- **Retailer data:** none held. Any future retailer data needs a written agreement covering permitted use, access, retention and publication. Its records must never be committed to git.

## 3. Dataset manifests and field mappings

| What | Where |
|---|---|
| Source registration, hashes, retrieval | `backend/app/services/importer.py`; the `source_dataset` and `source_file` tables |
| Column mapping and row validation (DQ rules) | `ml/pipeline/mapping.py` |
| Mappings: `sale_amount` → daily sales, normalised scale; `hours_stock_status[0..23]` → hourly availability; `stock_hour6_22_cnt` kept for checks only; encoded `store_id` / `product_id` → series key | same |
| Per-run manifests: sources, split, features, configuration | `ml/artefacts/runs/<run_id>/` (on the machine that trained; included in backups) |
| Data dictionary, ERD, contracts | Step 6 deliverable in the project documents; schema in `backend/alembic/versions/7e3a15fadd86_*` (37 tables) |

## 4. Environment setup

Follow `README.md` (Quick start, including the Windows section) and `docs/OPERATING_INSTRUCTIONS.md`.

- **Python:** 3.13 exactly. On Windows, 3.14 and later fail because `ray` has no wheel.
- **Database:** PostgreSQL 16.
- **Frontend:** Node and npm.
- **Dependencies:** locked in `requirements.lock.txt` and `frontend/package-lock.json`.
- **Settings:** in `.env`, with `.env.example` as the template; listed in the runbook, section 2.

## 5. Commands

| Task | Command |
|---|---|
| Import public data | `python scripts/run_import.py bulk --max-rows 10000` |
| Check import progress | `python scripts/import_progress.py` |
| Train a candidate run | `python scripts/run_training.py` |
| Review and promote, or roll back | `python scripts/promote_run.py --list`, then `--run <id> --by "<name>" --reason "<why>"` |
| Data validation report | `python scripts/validate_data.py` |
| Model evaluation report | `python scripts/evaluate_models.py` |
| Demonstration record (one series, its out-of-sample forecasts and later sales) | `python scripts/demo_series.py` |
| Monitoring | `python scripts/monitor.py` |
| Backup / verify restore | `python scripts/backup.py --out backups` / `--verify backups/<time>` |
| Repair duplicate series (databases imported before v0.10.0) | `python scripts/repair_duplicate_series.py`, then `--apply` |
| Tests | `pytest backend/tests`, `pytest ml/tests`, `cd frontend && npm test` (208 passing at v0.10.0) |

## 6. API and schema

- **API:** with the backend running, the API reference is at `/docs` (interactive) and `/openapi.json`. Routes are under `/api`.
  - **Health:** `/api/health/live`, `/ready`, `/pipeline`.
  - **R0 data:** sources, import batches, series, observations, model versions, evaluations, forecast runs.
  - **R1:** masters, recommendations, exports, receiving, waste. Until retailer records exist, they return empty lists, blocked states with reasons, or 409 for writes.
- **Schema:** 6 migrations; current head `c7d1e2f3a4b5`. Row-level security is FORCED on all tenant tables.
  - `freshflow_app`: runs the application.
  - `freshflow_owner`: migrations.
  - `freshflow_authresolver`: sign-in lookup.
  - `freshflow_backup`: read-only backups.

## 7. Model card

See `docs/MODEL_CARD.md`.

## 8. Operating limits

- **Forecasts:** normalised scale, encoded products, 7-day horizon. Never to be converted into units or orders.
- **A series needs** at least 77 contiguous real days to be forecast.
- **Ordering** is blocked until each product has:
  - a verified unit conversion;
  - a stock count;
  - freshness information (batch expiry or an approved rule);
  - supplier calendar and terms.

  Blocked means a null quantity with a reason. It never means zero.
- **Sign-in:** demo identities only. They are refused in production mode until an identity provider is chosen (ADR-004).
- **Bulk import** runs at about 13 MB/min (DF-15). Keep imports under `--max-rows 200000` per file on a laptop.

## 9. Daily schedule, monitoring, failure response, backup, restore and rollback

These are in `docs/RUNBOOK.md`:

| Topic | Runbook section |
|---|---|
| Schedule | 7 |
| Monitoring and alerts | 8 |
| Logs | 9 |
| Job failure and restart | 10 |
| Backup and restore test | 11 |
| Application rollback | 12 |
| Model rollback | 13 |
| Stop conditions | 14 |
| Pilot plan | 15 |
| Costs | 16 |

All except the pilot have been exercised.

## 10. Open work

See `CHANGELOG.md` ("Still open") and the Step 10 release report. In short:
- recruit a retailer and name the unassigned owners;
- choose hosting and an identity provider;
- DF-17: interval coverage;
- DF-18: bias, and mapping `hours_sale` for track A;
- DF-15: import speed;
- produce the real-data validation and evaluation reports.
