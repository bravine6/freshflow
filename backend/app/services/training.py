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
  7. save the next-origin forecast and a run summary with artefact hashes. Nothing in
     the database changes: the run is a CANDIDATE. promote_run() publishes it after a
     named reviewer approves it (Step 10: retraining must not promote itself), and
     promoting an older run is the model rollback.

Track A (available-period demand proxy) is not trained: its target needs hourly sales,
which the importer does not map (only daily sale_amount and the hourly stock flags), so
building it would mean inventing an hourly sales split. It stays registered ineligible
with that reason.
"""
from __future__ import annotations

import json
import logging
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.models.enums import AuditDecision, ForecastValidityStatus, ModelEligibilityStatus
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
            "SELECT series_id, event_date, bool_and(raw_stockout_flag = 0) AS in_stock "
            "FROM availability_observation WHERE organisation_id = :org GROUP BY series_id, event_date"
        ),
        conn, params={"org": str(organisation_id)},
    )
    conflicts = 0
    if not sales.empty:
        sales["y"] = sales["y"].astype(float)
        per_day = sales.groupby(["series_id", "event_date"])["y"].nunique()
        conflicts = int((per_day > 1).sum())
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


def _same_predictions(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    key = ["series_key", "origin", "target_date"]
    a, b = a.sort_values(key).reset_index(drop=True), b.sort_values(key).reset_index(drop=True)
    if len(a) != len(b) or not (a[key].astype(str).values == b[key].astype(str).values).all():
        return False
    for col in ("q10", "q50", "q90"):
        x, y = a[col].astype(float).to_numpy(), b[col].astype(float).to_numpy()
        if not np.allclose(np.nan_to_num(x, nan=-1), np.nan_to_num(y, nan=-1), atol=RELOAD_TOLERANCE):
            return False
    return True


def run_track_s_training(db: Session, organisation_id: uuid.UUID, artefact_root: Path = ARTEFACT_ROOT) -> TrainingOutcome:
    """Caller commits. Raises nothing for data problems: an untrainable state is returned
    as blocked_reason and written to the model_version rows instead."""
    cfg, h = EXP001_CONFIG, EXP001_CONFIG.horizon_days
    run_started = datetime.now(timezone.utc)
    run_id = run_started.strftime("%Y%m%dT%H%M%SZ")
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
        **_source_manifest(db, organisation_id), "series_used": len(series),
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
    log("candidate run saved; not promoted (scripts/promote_run.py publishes it after review)")
    return outcome


ARTEFACT_FILES = {"M-01": "M-01.json", "M-02": "M-02.json", "M-03": "M-03.pkl", "M-04": "M-04/nhits_model"}


def _digest(path: Path) -> str:
    """sha256 of a file, or of a directory's files (relative path + content), for the
    integrity check at promotion time."""
    import hashlib

    h = hashlib.sha256()
    files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
    for f in files:
        if path.is_dir():
            h.update(f.relative_to(path).as_posix().encode())
        h.update(hashlib.sha256(f.read_bytes()).hexdigest().encode())
    return h.hexdigest()


class PromotionError(Exception):
    pass


def promote_run(db: Session, organisation_id: uuid.UUID, run_dir: Path, promoted_by: str, reason: str) -> dict:
    """Publish a reviewed candidate run: its trained track S versions become the ones the
    app serves (eligibility, artefact, evaluations, next-origin forecast). The same call
    with an OLDER run id is the model rollback. Refuses if any saved artefact no longer
    matches the hash recorded when the run was trained. Caller commits."""
    summary_path = run_dir / "run_summary.json"
    if not summary_path.exists():
        raise PromotionError(f"{run_dir.name}: no run_summary.json (not a completed candidate run)")
    summary = json.loads(summary_path.read_text())
    evaluation = json.loads((run_dir / "evaluation.json").read_text())
    if not promoted_by.strip() or not reason.strip():
        raise PromotionError("a named reviewer and a reason are required to promote a run")
    for code, digest in summary["artefact_sha256"].items():
        if _digest(run_dir / "models" / ARTEFACT_FILES[code]) != digest:
            raise PromotionError(f"{code}: artefact changed since training (hash mismatch); refusing to promote")
    if not summary["trained"]:
        raise PromotionError("run trained no model; nothing to promote")

    run_started = datetime.fromisoformat(summary["run_started"])
    next_origin = date.fromisoformat(summary["next_origin"])
    headline = summary["headline_cohort"]
    versions = {
        mv.candidate_code: mv for mv in db.execute(
            select(ModelVersion).where(ModelVersion.organisation_id == organisation_id, ModelVersion.track == "S")
        ).scalars()
    }
    now = datetime.now(timezone.utc)
    changed = {}
    for code in CANDIDATES:
        mv = versions.get(code)
        if mv is None:
            continue
        previous = mv.config.get("training_run_id")
        if code not in summary["trained"]:
            mv.eligibility_status = ModelEligibilityStatus.INELIGIBLE
            mv.ineligibility_reason = summary["failed"].get(code, f"not trained in run {summary['run_id']}")
            mv.artefact_uri = None
            changed[code] = {"from_run": previous, "to": "ineligible"}
            continue
        artefact = run_dir / "models" / ARTEFACT_FILES[code]
        mv.eligibility_status = ModelEligibilityStatus.ELIGIBLE
        mv.ineligibility_reason = None
        mv.artefact_uri = (artefact.relative_to(REPO_ROOT) if artefact.is_relative_to(REPO_ROOT) else artefact).as_posix()
        history = list(mv.config.get("promotions", []))
        history.append({"run_id": summary["run_id"], "previous_run_id": previous, "at": now.isoformat(), "by": promoted_by, "reason": reason})
        mv.config = {**mv.config, "training_run_id": summary["run_id"], "selected_on_calibration": code == summary["selected_candidate"],
                     "promotions": history}

        existing = db.execute(
            select(ModelEvaluation).where(ModelEvaluation.model_version_id == mv.entity_id, ModelEvaluation.executed_at == run_started)
        ).scalars().all()
        evaluations = [(e.split_name, e.cohort, e) for e in existing]
        if not existing:  # re-promoting the same run reuses its rows instead of duplicating them
            for split in ("calibration", "final_test"):
                for cohort, m in evaluation[split][code].items():
                    ev = ModelEvaluation(
                        organisation_id=organisation_id, model_version_id=mv.entity_id, split_name=split, cohort=cohort,
                        mae=m["mae"], wape=m["wape"], signed_bias=m["signed_bias"], pinball_loss=m["pinball_loss"],
                        coverage=m["coverage"], executed_at=run_started,
                    )
                    db.add(ev)
                    evaluations.append((split, cohort, ev))
            db.flush()
        mv.evaluation_id = next((ev.entity_id for s, c, ev in evaluations if s == "final_test" and c == headline), None)

        for old in db.execute(
            select(ForecastRun).where(ForecastRun.model_version_id == mv.entity_id, ForecastRun.origin_date != next_origin)
        ).scalars():
            if old.validity != ForecastValidityStatus.STALE:
                old.block_reason = f"superseded by training run {summary['run_id']} (was: {old.block_reason or old.validity.value})"
                old.validity = ForecastValidityStatus.STALE

        run = db.execute(
            select(ForecastRun).where(ForecastRun.model_version_id == mv.entity_id, ForecastRun.origin_date == next_origin)
        ).scalars().first()
        if run is None:
            run = ForecastRun(organisation_id=organisation_id, store_id=None, model_version_id=mv.entity_id, fallback_of_run_id=None,
                              origin_date=next_origin, horizon_days=EXP001_CONFIG.horizon_days, requested_at=now, information_cutoff_at=now)
            db.add(run)
            db.flush()
        else:
            db.execute(delete(ForecastValue).where(ForecastValue.forecast_run_id == run.entity_id))
        preds = pd.read_csv(run_dir / f"forecast_next_origin_{code}.csv", parse_dates=["target_date"])
        values = []
        for r in preds.itertuples():
            for q, col in ((0.1, "q10"), (0.5, "q50"), (0.9, "q90")):
                v = getattr(r, col)
                if v is None or (isinstance(v, float) and np.isnan(v)):
                    continue  # point-only baselines publish no interval, never a made-up one
                values.append(ForecastValue(organisation_id=organisation_id, forecast_run_id=run.entity_id,
                                            series_id=uuid.UUID(str(r.series_key)), target_date=r.target_date.date(),
                                            quantile=q, value_normalised_scale=float(v)))
        db.add_all(values)
        run.validity = ForecastValidityStatus.VALID if values else ForecastValidityStatus.FAILED
        run.block_reason = None if values else "promoted model has no forecast values for the next origin"
        run.information_cutoff_at = run_started
        run.completed_at = now
        changed[code] = {"from_run": previous, "to_run": summary["run_id"]}

    from app.core.audit import record_audit

    record_audit(db, organisation_id=organisation_id, actor_user_id=None, action_code="model.promote_run",
                 target_entity_type="training_run", target_entity_id=None, decision=AuditDecision.ALLOWED,
                 after_state={"run_id": summary["run_id"], "by": promoted_by, "reason": reason, "changes": changed})
    db.flush()
    return changed


def clear_run_dir(run_dir: Path) -> None:
    shutil.rmtree(run_dir, ignore_errors=True)
