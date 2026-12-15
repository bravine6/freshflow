# Changelog

Changes are grouped by kind so their effects can be judged separately: **code**
(software behaviour), **model** (how forecasts are produced or published), **policy**
(ordering rules), and **operations**. Defect IDs refer to the Step 9 defect register.

## v0.10.1 — 15 Dec 2026 (Step 11: handover)

There is no change to application behaviour, models, policy or schema. Release status stays R0 research.

- `scripts/demo_series.py` picks one real series by a fixed rule, or by `--series`, from a saved run. It shows that series' final-test forecasts beside the sales recorded later, with the run id, dataset revision, file hashes and code version.
  - Output goes to `ml/artefacts/demo/` (gitignored).
  - Nothing is re-trained or re-predicted.
  - It was tested on synthetic data in a throwaway database, which was then deleted.
- `docs/HANDOVER.md` covers responsibilities (unassigned roles marked), source permissions, mappings, commands, API and schema, and operating limits.
- `docs/MODEL_CARD.md` describes the models, data, split, measured results and limits on use.

## v0.10.0 — 15 Dec 2026 (Step 10: refine and stage)

There are no changes to requirement IDs, data contracts or the database schema, and no new migration (head stays `c7d1e2f3a4b5`).

### Model
- **DF-16 — training no longer publishes models by itself.**
  - `run_training.py` now saves a *candidate* run: `run_summary.json` and the SHA-256 of each model file. It prints that the run was NOT promoted, and the app keeps serving the previous run.
  - The new `scripts/promote_run.py` publishes a run only with a named reviewer and a reason. It refuses if any model file has changed since training. It records the promotion in the audit log (`model.promote_run`) and in `model_version.config.promotions`.
  - Promoting an earlier run is the model rollback.
  - `run_training.py --promote --by … --reason …` keeps a one-step option for research use.
  - `GET /model-evaluations` returns the evaluations of the run each version currently serves.
- No change to the forecasting models, their features or the EXP-001 split. Any differences in forecasts come from data, not code.

### Code
- **DF-12 — duplicate series key.** The code fix shipped in Step 9. The new `scripts/repair_duplicate_series.py` fixes databases imported earlier:
  - it runs as a dry run by default;
  - it merges a "store0/product38" series into its "0/38" twin;
  - it stops with nothing changed if the twins hold conflicting values.
- **DF-14 — tests that only passed in one state.** The registry and forecast tests now check rules that hold whether or not a model has been trained. They were verified on both an untrained and a trained database.
- Hosting support:
  - `FRESHFLOW_STATIC_DIR` serves the built interface from the API on one address, with app routes working on reload;
  - unknown `/api/...` paths and missing assets return 404;
  - `FRESHFLOW_ALLOWED_ORIGINS` sets CORS;
  - with `FRESHFLOW_ENV=production`, the demo sign-in header is refused (503) until an identity provider exists (ADR-004).

### Policy
- No change. The order calculation (`compute_order_requirement`) is as in v0.9 (Step 9).

### Operations
- `scripts/monitor.py` and `config/monitoring_thresholds.json` check:
  - freshness;
  - failed imports;
  - rejected rows;
  - served model and its age;
  - bias and interval coverage on new actuals;
  - drift;
  - unknown products;
  - failed forecast runs.

  Retailer measures are reported BLOCKED until a retailer exists. The limits are proposals.
- `scripts/backup.py`: backup (database, model files, manifest) and `--verify` after a restore.
- **Found while testing the restore, and fixed:**
  - `pg_dump` cannot run as the owner, because forced row-level security binds the owner too. The bootstrap scripts now create a read-only `freshflow_backup` role (`DATABASE_BACKUP_URL`).
  - Dumps now keep object ownership. Without it, a restored database could not sign anyone in.
  - `bootstrap_db.sh` no longer prints passwords for roles that already existed.
- `docs/RUNBOOK.md` covers deployment, schedules, monitoring, restore, rollback, stop conditions, the pilot plan and costs.

### Still open
- DF-15: slow bulk import.
- DF-17: 80% interval under-covers. This is a model change and needs Data Scientist review.
- DF-18: under-forecast bias and track A. This is a scope change: `hours_sale` is not mapped.
- `data/manifests/bootstrap_identity.json` is tracked in git (low).

## v0.9 — commit 90ab674 (Step 9: test and validate)
- Validation scripts, the net order calculation, and the DF-12 and DF-13 fixes.
