"""Train and evaluate the EXP-001 track S candidates (M-01..M-04) on the real observations
already in the database, save every artefact, prove each saved model reloads and
reproduces its predictions, and only then mark it eligible with its artefact_uri.

Order of work keeps the final test untouched until selection is complete:
  1. load real daily sales (+ per-day stockout flags) for this organisation;
  2. select series whose contiguous run covers the full protocol and plan the split;
  3. fit / tune every candidate on train + dev only;
  4. score calibration and fix the selected candidate on it (recorded in the manifest);
  5. only then predict and score final_test;
  6. save artefacts, reload each and re-predict final_test; must match;
  7. save a hash-manifested candidate; publish only after an authenticated reviewer selects it.

Track A (available-period demand proxy) is not trained: its target needs hourly sales,
which the importer does not map (only daily sale_amount and the hourly stock flags), so
building it would mean inventing an hourly sales split. It stays registered ineligible
with that reason.
"""
from __future__ import annotations

import json
import hashlib
import importlib.metadata
import logging
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.models.enums import ForecastValidityStatus, ModelEligibilityStatus
from app.models.identity import ImportBatch, Series, SourceDataset, SourceFile
from app.models.observations_forecasting import ForecastRun, ForecastValue, ModelEvaluation, ModelVersion
from app.services.forecasting import CANDIDATE_CONFIG

from ml.pipeline import experiment as ex
from ml.pipeline.features import EXP001_CONFIG
from ml.pipeline.lightgbm_model import FEATURE_COLUMNS, LightGBMCandidateArtifact

REPO_ROOT = Path(__file__).resolve().parents[3]
ARTEFACT_ROOT = REPO_ROOT / "ml" / "artefacts" / "runs"
CANDIDATES = ("M-01", "M-02", "M-03", "M-04")
RELOAD_TOLERANCE = 1e-6
logger = logging.getLogger("freshflow.training")


@dataclass
class TrainingOutcome:
    run_id: str
    run_dir: Path | None
    trained: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    series_used: int = 0
    exclusions: dict[str, int] = field(default_factory=dict)
    selected_candidate: str | None = None
    blocked_reason: str | None = None
    metrics: dict = field(default_factory=dict)


def load_observations(db: Session, organisation_id: uuid.UUID) -> tuple[dict[str, pd.Series], dict[tuple[str, date], bool], dict[str, uuid.UUID], int]:
    """Daily sales per series from every imported source file (train and eval cover
    different dates of the same series) and a per-day 'no stockout hour recorded' flag.
    Returns (daily_by_key, in_stock, key -> series_id, conflicting duplicate days)."""
    conn = db.connection()
    sales = pd.read_sql(
        text(
            "SELECT so.series_id, so.event_date, so.sale_amount_source_scale AS y "
            "FROM sales_observation so WHERE so.organisation_id = :org AND so.grain = 'DAILY'"
        ),
        conn, params={"org": str(organisation_id)},
    )
    availability = pd.read_sql(
        text(
            "SELECT series_id, event_date, (count(DISTINCT hour_index) = 24 AND count(*) = 24 AND bool_and(raw_stockout_flag = 0)) AS in_stock "
            "FROM availability_observation WHERE organisation_id = :org GROUP BY series_id, event_date"
        ),
        conn, params={"org": str(organisation_id)},
    )
    conflicts = 0
    if not sales.empty:
        sales["y"] = sales["y"].astype(float)
        per_day = sales.groupby(["series_id", "event_date"])["y"].nunique()
        conflicts = int((per_day > 1).sum())
        if conflicts:
            raise ValueError(f"conflicting_daily_observations: {conflicts} series/day keys; resolve source records before training")
        sales = sales.drop_duplicates(["series_id", "event_date"], keep="first")
    daily: dict[str, pd.Series] = {}
    key_to_id: dict[str, uuid.UUID] = {}
    for series_id, grp in sales.groupby("series_id"):
        key = str(series_id)
        key_to_id[key] = uuid.UUID(key)
        daily[key] = pd.Series(grp["y"].to_numpy(), index=pd.to_datetime(grp["event_date"])).sort_index()
    in_stock = {(str(r.series_id), r.event_date): bool(r.in_stock) for r in availability.itertuples()}
    return daily, in_stock, key_to_id, conflicts


def _source_manifest(db: Session, organisation_id: uuid.UUID) -> dict:
    dataset = db.execute(select(SourceDataset).where(SourceDataset.organisation_id == organisation_id)).scalars().first()
    files = db.execute(select(SourceFile).where(SourceFile.organisation_id == organisation_id)).scalars().all()
    batches = db.execute(select(ImportBatch).where(ImportBatch.organisation_id == organisation_id)).scalars().all()
    return {
        "dataset": dataset.namespace if dataset else None,
        "pinned_revision": dataset.pinned_revision if dataset else None,
        "license": dataset.license if dataset else None,
        "source_files": [{"filename": f.filename, "sha256": f.sha256, "retrieval_status": f.retrieval_status.value} for f in files],
        "import_batches": [
            {"id": str(b.entity_id), "idempotency_key": b.idempotency_key, "status": b.status.value,
             "accepted_rows": int(b.accepted_rows or 0), "total_source_rows": int(b.total_source_rows or 0),
             "note": b.failure_reason}
            for b in batches
        ],
    }


def _write_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n")


def execution_provenance() -> dict:
    def git(*args):
        result = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
        return result.stdout.strip() if result.returncode == 0 else None
    files = {}
    for folder in ("backend/app", "ml/pipeline"):
        for path in sorted((REPO_ROOT / folder).rglob("*.py")):
            files[path.relative_to(REPO_ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    lock = REPO_ROOT / "requirements.lock.txt"
    return {"code_commit": git("rev-parse", "HEAD"), "code_dirty": bool(git("status", "--porcelain")),
            "code_files_sha256": files, "python_version": sys.version,
            "requirements_sha256": hashlib.sha256(lock.read_bytes()).hexdigest(),
            "package_versions": {name: importlib.metadata.version(name) for name in ("numpy", "pandas", "lightgbm", "neuralforecast", "torch")},
            "protocol_id": "EXP-001-legacy-calibration-selection", "protocol_review": "pending: differs from Step 5 draft; research only"}


def _same_predictions(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    key = ["series_key", "origin", "target_date"]
    a, b = a.sort_values(key).reset_index(drop=True), b.sort_values(key).reset_index(drop=True)
    if len(a) != len(b) or not (a[key].astype(str).values == b[key].astype(str).values).all():
        return False
    for col in ("q10", "q50", "q90"):
        x, y = a[col].astype(float).to_numpy(), b[col].astype(float).to_numpy()
        if not np.array_equal(np.isnan(x), np.isnan(y)) or not np.allclose(np.nan_to_num(x, nan=-1), np.nan_to_num(y, nan=-1), atol=RELOAD_TOLERANCE, rtol=0):
            return False
    return True


def run_track_s_training(db: Session, organisation_id: uuid.UUID, artefact_root: Path = ARTEFACT_ROOT) -> TrainingOutcome:
    """Caller commits. Raises nothing for data problems: an untrainable state is returned
    as blocked_reason and written to the model_version rows instead."""
    cfg, h = EXP001_CONFIG, EXP001_CONFIG.horizon_days
    run_started = datetime.now(timezone.utc)
    run_id = run_started.strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid.uuid4().hex[:8]
    outcome = TrainingOutcome(run_id=run_id, run_dir=None)

    daily, in_stock, key_to_id, conflicts = load_observations(db, organisation_id)
    selection = ex.select_series(daily, cfg)
    outcome.exclusions = dict(selection.exclusions)
    outcome.series_used = len(selection.series)
    if not selection.series:
        outcome.blocked_reason = (
            f"insufficient_history: none of the {len(daily)} real series on file has a contiguous run of "
            f">= {cfg.min_contiguous_days_required} days ({dict(selection.exclusions)})"
        )
        return outcome

    run_dir = artefact_root / run_id
    (run_dir / "models").mkdir(parents=True, exist_ok=True)
    outcome.run_dir = run_dir
    handler = logging.FileHandler(run_dir / "training.log")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        return _train(db, organisation_id, selection, in_stock, key_to_id, conflicts, run_dir, run_started, outcome)
    finally:
        logger.removeHandler(handler)
        handler.close()


def _train(db, organisation_id, selection, in_stock, key_to_id, conflicts, run_dir, run_started, outcome) -> TrainingOutcome:
    cfg, h = EXP001_CONFIG, EXP001_CONFIG.horizon_days
    series = selection.series
    plan = ex.plan_split(selection.common_end, cfg)
    log = logger.info
    log("run %s: %d series used, exclusions %s, conflicting duplicate days %d", outcome.run_id, len(series), dict(selection.exclusions), conflicts)
    log("split %s", plan.as_dict())

    _write_json(run_dir / "source_manifest.json", {
        **_source_manifest(db, organisation_id), "execution": execution_provenance(), "series_used": len(series),
        "series_excluded": dict(selection.exclusions), "conflicting_duplicate_days_dropped": conflicts,
        "series_ids": sorted(series),
    })
    _write_json(run_dir / "split_manifest.json", {
        **plan.as_dict(), "convention": "origin tau: data dated < tau is known; targets tau .. tau+h-1",
        "horizon_days": h, "exp001": EXP001_CONFIG.__dict__,
    })
    _write_json(run_dir / "feature_schema.json", {
        "M-03_features": FEATURE_COLUMNS,
        "definitions": {
            **{f"lag_{k}": f"real sale_amount on tau-{k}" for k in cfg.lag_days},
            **{f"rolling_mean_{w}": f"mean of the {w} real days before tau" for w in cfg.rolling_windows},
            "weekday": "weekday of tau (0=Monday)",
        },
        "known_future_inputs": "none (no forecast weather archive or pre-announced promotions supplied; omitted)",
        "target": "track S: observed daily sale_amount, normalised scale (censored on stockout days)",
    })

    # 3. fit / tune on train + dev only
    fitted: dict[str, dict] = {}
    log("M-02: choosing window on dev")
    ma_window, ma_dev_maes = ex.select_ma_window(series, plan.dev_origins, h)
    fitted["M-01"] = {"method": "same-weekday lag-7"}
    fitted["M-02"] = {"window": ma_window, "dev_mae_by_window": ma_dev_maes}
    log("M-02 window %d (dev MAE %s)", ma_window, ma_dev_maes)

    lgbm_artifact = None
    try:
        log("M-03: fitting LightGBM (%d steps x %d quantiles x 8-point grid)", h, len(ex.QUANTILES))
        lgbm_artifact, lgbm_rows = ex.fit_m03(series, plan, h)
        fitted["M-03"] = {"rows": lgbm_rows, "chosen_params": {f"step{s}_q{q}": p for (s, q), p in lgbm_artifact.chosen_params.items()}}
    except Exception as exc:  # noqa: BLE001
        outcome.failed["M-03"] = f"fit failed: {type(exc).__name__}: {exc}"
        logger.exception("M-03 fit failed")

    nhits_dir = None
    try:
        from ml.pipeline.nhits_model import train_nhits_candidate

        log("M-04: fitting NHITS (2 architectures x 3 seeds)")
        nhits = train_nhits_candidate(ex.nhits_training_frame(series, plan), run_dir / "models" / "M-04")
        if nhits is None:
            raise ValueError("no series long enough for NHITS input_size + horizon")
        nhits_dir = nhits.model_path
        nhits.save_manifest(run_dir / "models" / "M-04" / "selection.pkl")
        fitted["M-04"] = {"chosen_mlp_units": nhits.chosen_mlp_units, "chosen_seed": nhits.chosen_seed, "validation_loss": nhits.validation_loss}
    except Exception as exc:  # noqa: BLE001
        outcome.failed["M-04"] = f"fit failed: {type(exc).__name__}: {exc}"
        logger.exception("M-04 fit failed")

    def predict(code: str, origins) -> pd.DataFrame:
        if code == "M-01":
            return ex.predict_m01(series, origins, h)
        if code == "M-02":
            return ex.predict_m02(series, origins, h, ma_window)
        if code == "M-03":
            return ex.predict_m03(lgbm_artifact, series, origins, h)
        return ex.predict_m04(nhits_dir, series, origins)

    available = [c for c in CANDIDATES if c not in outcome.failed]

    # 4. calibration, then freeze the selection before touching final_test
    cal_actuals = ex.actuals_frame(series, plan.calibration_origins, h)
    cal_metrics = {c: ex.evaluate(predict(c, plan.calibration_origins), cal_actuals, in_stock) for c in available}
    headline = "in_stock_days" if any(m.get("in_stock_days", {}).get("n") for m in cal_metrics.values()) else "all_days"
    ranked = sorted(available, key=lambda c: (cal_metrics[c][headline]["mae"] if cal_metrics[c][headline]["mae"] is not None else float("inf"), CANDIDATES.index(c)))
    outcome.selected_candidate = ranked[0] if ranked else None
    log("calibration %s MAE: %s -> selected %s", headline, {c: cal_metrics[c][headline]["mae"] for c in available}, outcome.selected_candidate)

    # 5. final test, only now
    test_actuals = ex.actuals_frame(series, plan.test_origins, h)
    test_preds = {c: predict(c, plan.test_origins) for c in available}
    test_metrics = {c: ex.evaluate(test_preds[c], test_actuals, in_stock) for c in available}

    # 6. save artefacts, reload, re-predict final_test
    models_dir = run_dir / "models"
    _write_json(models_dir / "M-01.json", fitted["M-01"])
    _write_json(models_dir / "M-02.json", {"window": ma_window})
    if lgbm_artifact is not None:
        lgbm_artifact.save(models_dir / "M-03.pkl")
    reloaded: dict[str, pd.DataFrame] = {}
    for code in available:
        try:
            if code == "M-01":
                assert json.loads((models_dir / "M-01.json").read_text())["method"] == "same-weekday lag-7"
                reloaded[code] = ex.predict_m01(series, plan.test_origins, h)
            elif code == "M-02":
                w = json.loads((models_dir / "M-02.json").read_text())["window"]
                reloaded[code] = ex.predict_m02(series, plan.test_origins, h, w)
            elif code == "M-03":
                reloaded[code] = ex.predict_m03(LightGBMCandidateArtifact.load(models_dir / "M-03.pkl"), series, plan.test_origins, h)
            else:
                reloaded[code] = ex.predict_m04(nhits_dir, series, plan.test_origins)
            if not _same_predictions(test_preds[code], reloaded[code]):
                outcome.failed[code] = "reload_check_failed: reloaded artefact did not reproduce its final_test predictions"
        except Exception as exc:  # noqa: BLE001
            outcome.failed[code] = f"reload_check_failed: {type(exc).__name__}: {exc}"
            logger.exception("%s reload failed", code)
    outcome.trained = [c for c in available if c not in outcome.failed]
    log("reload check passed for %s; failed %s", outcome.trained, outcome.failed)

    for code in available:
        test_preds[code].to_csv(run_dir / f"predictions_final_test_{code}.csv", index=False)
    outcome.metrics = {"calibration": cal_metrics, "final_test": test_metrics}
    _write_json(run_dir / "training_config.json", {
        "candidates": {c: CANDIDATE_CONFIG[c]["config"] for c in CANDIDATES}, "fitted": fitted,
        "post_processing": "M-03/M-04 quantiles clipped at 0 and sorted per row (no crossing); M-01/M-02 point only",
        "selection_rule": f"lowest calibration {headline} MAE, ties to the simpler candidate; fixed before final_test",
        "selected_candidate": outcome.selected_candidate,
    })
    _write_json(run_dir / "evaluation.json", {"headline_cohort": headline, **outcome.metrics, "failed": outcome.failed})
    # 7. the forecast the interface would show (origin = first day after the data), saved
    #    with the run so promotion can publish it later without retraining.
    for code in outcome.trained:
        predict(code, (plan.next_origin,)).to_csv(run_dir / f"forecast_next_origin_{code}.csv", index=False)
    artefact_paths = {c: run_dir / "models" / ARTEFACT_FILES[c] for c in outcome.trained}
    _write_json(run_dir / "run_summary.json", {
        "run_id": outcome.run_id, "run_started": run_started.isoformat(), "trained": outcome.trained, "failed": outcome.failed,
        "selected_candidate": outcome.selected_candidate, "headline_cohort": headline,
        "next_origin": plan.next_origin.isoformat(), "series_used": outcome.series_used,
        "artefact_sha256": {c: _digest(p) for c, p in artefact_paths.items()},
    })
    _write_json(run_dir / "artefact_manifest.json", {
        p.relative_to(run_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(run_dir.rglob("*")) if p.is_file() and p.name not in {"training.log", "artefact_manifest.json"}
    })
    log("candidate run saved; not promoted (scripts/promote_run.py publishes it after review)")
    return outcome


def _persist(db, organisation_id, outcome, plan, series, key_to_id, run_dir, run_started, predict, headline) -> None:
    templates = {
        mv.candidate_code: mv for mv in db.execute(
            select(ModelVersion).where(ModelVersion.organisation_id == organisation_id, ModelVersion.track == "S")
        ).scalars()
    }
    now = datetime.now(timezone.utc)
    for code in CANDIDATES:
        template = templates.get(code)
        if template is None:
            continue
        # A training execution gets a NEW identity. Earlier forecasts/evaluations keep
        # pointing to the exact artefact that produced them, including after retraining.
        mv = ModelVersion(organisation_id=organisation_id, source_dataset_id=template.source_dataset_id,
                          store_id=template.store_id, candidate_code=code, display_name=template.display_name,
                          track="S", config={**CANDIDATE_CONFIG[code]["config"], "training_run_id": outcome.run_id,
                                             "protocol_review": "pending; research only", "operational_promotion": False},
                          registered_at=datetime.now(timezone.utc))
        db.add(mv)
        db.flush()
        if code not in outcome.trained:
            mv.eligibility_status = ModelEligibilityStatus.INELIGIBLE
            mv.ineligibility_reason = outcome.failed.get(code, "not trained in this run")
            mv.artefact_uri = None
            continue
        artefact = run_dir / "models" / ({"M-01": "M-01.json", "M-02": "M-02.json", "M-03": "M-03.pkl"}.get(code) or "M-04/nhits_model")
        mv.eligibility_status = ModelEligibilityStatus.ELIGIBLE
        mv.ineligibility_reason = None
        mv.artefact_uri = (artefact.relative_to(REPO_ROOT) if artefact.is_relative_to(REPO_ROOT) else artefact).as_posix()
        mv.config = {**mv.config, "training_run_id": outcome.run_id, "selected_on_calibration": code == outcome.selected_candidate}

        evaluations = []
        for split in ("calibration", "final_test"):
            for cohort, m in outcome.metrics[split][code].items():
                ev = ModelEvaluation(
                    organisation_id=organisation_id, model_version_id=mv.entity_id, split_name=split, cohort=cohort,
                    mae=m["mae"], wape=m["wape"], signed_bias=m["signed_bias"], pinball_loss=m["pinball_loss"],
                    coverage=m["coverage"], executed_at=run_started,
                )
                db.add(ev)
                evaluations.append((split, cohort, ev))
        db.flush()
        mv.evaluation_id = next((ev.entity_id for s, c, ev in evaluations if s == "final_test" and c == headline), None)

        # Earlier runs of this version (e.g. blocked before enough data existed) stay as
        # history but are marked stale so their old reasons are not read as current.
        for old in db.execute(
            select(ForecastRun).where(ForecastRun.model_version_id == mv.entity_id, ForecastRun.origin_date != plan.next_origin)
        ).scalars():
            if old.validity != ForecastValidityStatus.STALE:
                old.validity = ForecastValidityStatus.STALE
                old.block_reason = f"superseded by training run {outcome.run_id} (was: {old.block_reason or old.validity.value})"

        # The forecast the interface shows: origin = first day after the data.
        run = db.execute(
            select(ForecastRun).where(ForecastRun.model_version_id == mv.entity_id, ForecastRun.origin_date == plan.next_origin)
        ).scalars().first()
        if run is None:
            run = ForecastRun(organisation_id=organisation_id, store_id=None, model_version_id=mv.entity_id, fallback_of_run_id=None,
                              origin_date=plan.next_origin, horizon_days=EXP001_CONFIG.horizon_days, requested_at=now,
                              information_cutoff_at=now)
            db.add(run)
            db.flush()
        else:
            db.execute(delete(ForecastValue).where(ForecastValue.forecast_run_id == run.entity_id))
        preds = predict(code, (plan.next_origin,))
        values = []
        for r in preds.itertuples():
            for q, col in ((0.1, "q10"), (0.5, "q50"), (0.9, "q90")):
                v = getattr(r, col)
                if v is None or (isinstance(v, float) and np.isnan(v)):
                    continue  # point-only baselines publish no interval, never a made-up one
                values.append(ForecastValue(organisation_id=organisation_id, forecast_run_id=run.entity_id,
                                            series_id=key_to_id[r.series_key], target_date=r.target_date,
                                            quantile=q, value_normalised_scale=float(v)))
        db.add_all(values)
        run.validity = ForecastValidityStatus.VALID if values else ForecastValidityStatus.FAILED
        run.block_reason = None if values else "trained model produced no forecast values for the next origin"
        run.information_cutoff_at = now
        run.completed_at = datetime.now(timezone.utc)
    db.flush()


ARTEFACT_FILES = {"M-01": "M-01.json", "M-02": "M-02.json", "M-03": "M-03.pkl", "M-04": "M-04/nhits_model"}


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
    for file in files:
        if path.is_dir():
            h.update(file.relative_to(path).as_posix().encode())
        h.update(hashlib.sha256(file.read_bytes()).hexdigest().encode())
    return h.hexdigest()


class PromotionError(Exception):
    pass


def promote_run(db: Session, organisation_id: uuid.UUID, run_dir: Path, promoted_by: str, reason: str) -> dict:
    """Publish a reviewed R0 run without changing any earlier model identity or forecast.
    --by is an active Data Scientist/Admin login subject, not an unverified display name.
    Both initial publication and rollback retain an audit entry and exact artefact hashes.
    """
    from types import SimpleNamespace
    from scripts.publish_model import publish
    run_dir = run_dir.resolve()
    if not run_dir.is_relative_to(ARTEFACT_ROOT.resolve()) or not reason.strip():
        raise PromotionError("A run under ml/artefacts/runs and a reason are required.")
    actor = db.execute(text("SELECT * FROM resolve_principal(:subject)"), {"subject": promoted_by}).fetchone()
    if actor is None or actor.organisation_id != organisation_id or actor.role not in {"ADMIN", "DATA_SCIENTIST"}:
        raise PromotionError("--by must identify an active Data Scientist/Admin in this workspace.")
    required = ["run_summary.json", "artefact_manifest.json", "evaluation.json", "source_manifest.json"]
    if any(not (run_dir / filename).is_file() for filename in required):
        raise PromotionError("Completed, hash-manifested candidate evidence is required; legacy runs need validation before publication.")
    hashes = json.loads((run_dir / "artefact_manifest.json").read_text())
    for relative, expected in hashes.items():
        file = (run_dir / relative).resolve()
        if not file.is_relative_to(run_dir) or not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest() != expected:
            raise PromotionError(f"Run file integrity mismatch: {relative}")
    summary = json.loads((run_dir / "run_summary.json").read_text())
    source = json.loads((run_dir / "source_manifest.json").read_text())
    if not summary["trained"]:
        raise PromotionError("No trained candidate to publish.")
    required_hashes = {"run_summary.json", "evaluation.json", "source_manifest.json"}
    required_hashes.update(f"forecast_next_origin_{code}.csv" for code in summary["trained"])
    if not required_hashes.issubset(hashes):
        raise PromotionError("Run manifest does not cover forecasts and evaluation/source manifests.")
    dataset = db.execute(select(SourceDataset).where(SourceDataset.organisation_id == organisation_id)).scalars().first()
    if dataset is None or source.get("dataset") != dataset.namespace or source.get("pinned_revision") != dataset.pinned_revision:
        raise PromotionError("Source dataset/revision differs from the reviewed run.")
    ids = {key: uuid.UUID(key) for key in source["series_ids"]}
    present = set(db.execute(select(Series.entity_id).where(Series.organisation_id == organisation_id,
                                                           Series.entity_id.in_(list(ids.values())))).scalars())
    if present != set(ids.values()):
        raise PromotionError("One or more reviewed source series are absent from this workspace.")
    existing = list(db.execute(select(ModelVersion).where(ModelVersion.organisation_id == organisation_id,
                         ModelVersion.config["training_run_id"].astext == summary["run_id"])).scalars())
    if not existing:
        evaluation = json.loads((run_dir / "evaluation.json").read_text())
        outcome = TrainingOutcome(run_id=summary["run_id"], run_dir=run_dir, trained=summary["trained"],
                                  failed=summary["failed"], selected_candidate=summary["selected_candidate"],
                                  metrics={split: evaluation[split] for split in ("calibration", "final_test")})
        next_origin = date.fromisoformat(summary["next_origin"])
        def predictions(code, origins):
            frame = pd.read_csv(run_dir / f"forecast_next_origin_{code}.csv", parse_dates=["origin", "target_date"])
            frame["origin"] = frame["origin"].dt.date
            frame["target_date"] = frame["target_date"].dt.date
            if set(frame["origin"]) != {next_origin} or not set(frame["series_key"]).issubset(ids):
                raise PromotionError("Saved forecast origin/series differ from the reviewed run.")
            return frame
        _persist(db, organisation_id, outcome, SimpleNamespace(next_origin=next_origin), {}, ids, run_dir,
                 datetime.fromisoformat(summary["run_started"]), predictions, summary["headline_cohort"])
        existing = list(db.execute(select(ModelVersion).where(ModelVersion.organisation_id == organisation_id,
                             ModelVersion.config["training_run_id"].astext == summary["run_id"])).scalars())
    changed = {}
    try:
        for version in existing:
            if version.candidate_code in summary["trained"]:
                changed[version.candidate_code] = publish(db, organisation_id, version.entity_id, promoted_by, reason)
    except ValueError as error:
        raise PromotionError(str(error)) from error
    return changed

def clear_run_dir(run_dir: Path) -> None:
    shutil.rmtree(run_dir, ignore_errors=True)
