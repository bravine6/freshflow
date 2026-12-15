"""Step 10 regression/fault tests. Retailer-shaped records below are TEST-ONLY,
inside the isolated test database's rollback transaction; they are never pilot evidence.
"""
import base64
import hashlib
import json
import math
import uuid
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.db import set_tenant_scope
from app.models.enums import ApprovalDecision, ModelEligibilityStatus, RecommendationReviewStatus, ReceivingStatus
from app.services.ordering_policy import DemandForecast, StockLotSnapshot, compute_order_requirement, project_fefo_availability, round_to_case_pack
from app.services.receiving import derive_receiving_status, validate_receipt_quantities
from ml.pipeline.experiment import evaluate


def test_tiny_positive_need_orders_one_full_pack():
    assert round_to_case_pack(0.000001, 10_000, None).ordered_quantity == 10_000


def test_interval_monitor_never_pairs_two_different_series_with_equal_sales():
    from scripts.monitor import observed_interval_coverage
    group = pd.DataFrame([['R', 'A', '2024-01-01', .1, 6, 5], ['R', 'A', '2024-01-01', .9, 10, 5],
                          ['R', 'B', '2024-01-01', .1, 0, 5], ['R', 'B', '2024-01-01', .9, 4, 5]],
                         columns=['forecast_run_id', 'series_id', 'target_date', 'quantile', 'v', 'y'])
    assert observed_interval_coverage(group) == 0  # both actuals are outside their own intervals


def test_interval_monitor_refuses_an_unmatched_quantile():
    from scripts.monitor import observed_interval_coverage
    group = pd.DataFrame([['R', 'A', '2024-01-01', .1, 6, 5]],
                         columns=['forecast_run_id', 'series_id', 'target_date', 'quantile', 'v', 'y'])
    with pytest.raises(ValueError):
        observed_interval_coverage(group)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_receipts_rejected(bad):
    with pytest.raises(ValueError):
        validate_receipt_quantities(bad, bad, 0)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1])
def test_invalid_pack_inputs_rejected(bad):
    with pytest.raises(ValueError):
        round_to_case_pack(1, bad, None)


def test_zero_received_can_be_explicitly_closed_short():
    assert derive_receiving_status(20, 0, True) == ReceivingStatus.CLOSED_SHORT


def test_duplicate_lot_ids_cannot_destroy_quantity():
    d = date(2026, 1, 1)
    with pytest.raises(ValueError, match="duplicate"):
        project_fefo_availability([StockLotSnapshot("A", 10, d), StockLotSnapshot("A", 15, d)], 5, d, d + timedelta(days=1))


@pytest.mark.parametrize("future,life", [(True, 7), (False, None), (False, 1)])
def test_future_forecast_and_unknown_or_short_new_life_block(future, life):
    d = date(2026, 1, 1)
    forecast = DemandForecast({d + timedelta(days=i): 10 for i in range(3)}, "each", d + timedelta(days=int(future)))
    result = compute_order_requirement(lots=[], stock_unit="each", incoming=[], forecast=forecast, as_of=d,
        delivery_date=d, coverage_end=d + timedelta(days=3), new_lot_usable_days=life, pack_size=1, minimum_order_qty=None)
    assert result.status == "blocked" and result.ordered_quantity is None


@pytest.mark.parametrize("mutation", ["missing", "extra", "duplicate", "nan"])
def test_evaluation_refuses_incomplete_or_invalid_observations(mutation):
    actual = pd.DataFrame([["A", date(2026, 1, 1), date(2026, 1, 1), 2],
                           ["A", date(2026, 1, 1), date(2026, 1, 2), 4]], columns=["series_key", "origin", "target_date", "actual"])
    predictions = actual.drop(columns="actual").assign(q10=None, q50=[2., 4.], q90=None)
    if mutation == "missing":
        predictions = predictions.iloc[:1]
    elif mutation == "extra":
        predictions = pd.concat([predictions, predictions.iloc[:1].assign(series_key="B")], ignore_index=True)
    elif mutation == "duplicate":
        predictions = pd.concat([predictions, predictions.iloc[:1]], ignore_index=True)
    else:
        predictions.loc[0, "q50"] = float("nan")
    with pytest.raises(ValueError):
        evaluate(predictions, actual, None)


def staging_headers(client, monkeypatch, tmp_path):
    settings = get_settings()
    salt = b"isolated-stage-test"
    password = "known-QA-password-only"
    account = "datascientist@freshflow.local"
    path = tmp_path / "accounts.json"
    path.write_text(json.dumps({account: {"salt": salt.hex(), "digest": hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000).hex()}}))
    monkeypatch.setattr(settings, "freshflow_env", "staging")
    monkeypatch.setattr(settings, "freshflow_accounts_file", path)
    return {"Authorization": "Basic " + base64.b64encode(f"{account}:{password}".encode()).decode()}


def test_staging_header_cannot_impersonate_admin(client, monkeypatch, tmp_path):
    headers = staging_headers(client, monkeypatch, tmp_path)
    headers["X-Demo-User"] = "admin@freshflow.local"
    response = client.get("/api/session", headers=headers)
    assert response.status_code == 200 and response.json()["roleHint"] == "data_scientist"
    assert client.get("/api/audit-records", headers=headers).status_code == 403


def test_staging_requires_password_and_refuses_cross_origin_writes(client, monkeypatch, tmp_path):
    headers = staging_headers(client, monkeypatch, tmp_path)
    assert client.get("/api/series", headers={"X-Demo-User": "admin@freshflow.local"}).status_code == 401
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200
    response = client.post("/api/import-batches/disclosed-sample", headers={**headers, "Origin": "https://example.invalid"})
    assert response.status_code == 403
    assert client.get("http://untrusted.invalid/healthz", headers=headers).status_code == 400


def test_conflicting_source_targets_block_training(client):
    from app.models.identity import SourceFile
    from app.models.observations_forecasting import SalesObservation
    from app.services.training import load_observations
    org = client.qa_org_id
    with client.qa_session_factory() as db:
        set_tenant_scope(db, str(org))
        row = db.execute(select(SalesObservation)).scalars().first()
        alternative_file = db.execute(select(SourceFile).where(SourceFile.entity_id != row.source_file_id)).scalars().first()
        db.add(SalesObservation(organisation_id=org, series_id=row.series_id, source_file_id=alternative_file.entity_id,
            import_batch_id=row.import_batch_id, event_date=row.event_date, grain=row.grain, hour_index=None,
            sale_amount_source_scale=999, unit_label=row.unit_label, source_row_locator="TEST fault injection only"))
        db.flush()
        with pytest.raises(ValueError, match="conflicting_daily_observations"):
            load_observations(db, org)


def test_trained_identity_cannot_be_overwritten(client):
    from app.models.observations_forecasting import ModelVersion
    org = client.qa_org_id
    with client.qa_session_factory() as db:
        set_tenant_scope(db, str(org))
        version = ModelVersion(organisation_id=org, candidate_code="M-02", display_name="TEST rollback-only registry fixture",
            track="S", config={"training_run_id": "test-only"}, artefact_uri="test-original.json",
            eligibility_status=ModelEligibilityStatus.ELIGIBLE, registered_at=datetime.now(timezone.utc))
        db.add(version)
        db.flush()
        version.artefact_uri = "replacement.json"
        with pytest.raises(DBAPIError, match="immutable"):
            db.flush()


def test_exact_approval_export_retry_and_override_invalidation(client, monkeypatch):
    from app.models.retailer_masters import Store, ProductMaster
    from app.models.purchasing_audit import Approval, RecommendationLine, RecommendationVersion
    from app.services import recommendation_workflow as workflow
    org = client.qa_org_id
    monkeypatch.setattr(workflow, "require_r1_ready", lambda db, organisation_id: None)  # test-only gate override
    with client.qa_session_factory() as db:
        set_tenant_scope(db, str(org))
        actor = db.execute(text("SELECT * FROM resolve_principal('admin@freshflow.local')")).fetchone()
        store, product = Store(organisation_id=org, external_store_code="TEST ONLY"), ProductMaster(organisation_id=org, base_unit="each")
        db.add_all([store, product]); db.flush()
        version = RecommendationVersion(organisation_id=org, store_id=store.entity_id, planning_revision=1,
            review_status=RecommendationReviewStatus.APPROVED, created_at=datetime.now(timezone.utc))
        db.add(version); db.flush()
        line = RecommendationLine(organisation_id=org, recommendation_version_id=version.entity_id, product_id=product.entity_id,
            order_unit="each", suggested_quantity=12)
        approval = Approval(organisation_id=org, recommendation_version_id=version.entity_id, reviewer_user_id=actor.user_id,
            decision=ApprovalDecision.APPROVED, decided_at=datetime.now(timezone.utc))
        db.add_all([line, approval]); db.flush()
        with pytest.raises(ValueError, match="live approval"):
            workflow.export_recommendation_version(db, organisation_id=org, recommendation_version_id=version.entity_id, approval_id=uuid.uuid4())
        first = workflow.export_recommendation_version(db, organisation_id=org, recommendation_version_id=version.entity_id, approval_id=approval.entity_id)
        second = workflow.export_recommendation_version(db, organisation_id=org, recommendation_version_id=version.entity_id, approval_id=approval.entity_id)
        assert first.entity_id == second.entity_id
        newer = workflow.override_recommendation_line(db, organisation_id=org, actor_user_id=actor.user_id,
            prior_line_id=line.entity_id, overridden_quantity=6, reason_text="TEST ONLY numeric override")
        copied = db.execute(select(RecommendationLine).where(RecommendationLine.recommendation_version_id == newer.entity_id)).scalars().all()
        assert len(copied) == 1 and copied[0].suggested_quantity == 6
        assert approval.invalidated_at is not None and version.review_status == RecommendationReviewStatus.STALE
        with pytest.raises(ValueError, match="not approved"):
            workflow.export_recommendation_version(db, organisation_id=org, recommendation_version_id=version.entity_id, approval_id=approval.entity_id)
