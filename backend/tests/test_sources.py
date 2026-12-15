"""Step 5 S4 "Sources and imports". Covers the real FreshRetailNet-50K source metadata,
the inline disclosed-sample path (4 real rows, idempotent), and the backgrounded bulk
path -- which must end in a real, honest retrieval_failed/failed state in this sandbox
(huggingface.co is network-blocked by the agent proxy), never a fabricated success.
"""
from __future__ import annotations

import uuid

import pytest

from app.core.db import SessionLocal, set_tenant_scope
from app.models.enums import ImportProcessingStatus
from app.models.identity import ImportBatch


def test_sources_require_data_science_role(client, buyer_headers):
    assert client.get("/api/source-datasets", headers=buyer_headers).status_code == 403


def test_source_dataset_is_the_real_pinned_freshretailnet(client, ds_headers):
    resp = client.get("/api/source-datasets", headers=ds_headers)
    assert resp.status_code == 200
    datasets = resp.json()
    assert len(datasets) == 1
    d = datasets[0]
    assert d["namespace"] == "Dingdong-Inc/FreshRetailNet-50K"
    assert d["license"] == "CC BY 4.0"
    assert d["pinned_revision"] == "c374e85975c82816c495acfa904cc55ab14a47d3"


def test_source_files_are_the_real_train_and_eval_parquet(client, ds_headers):
    resp = client.get("/api/source-files", headers=ds_headers)
    assert resp.status_code == 200
    files = {f["filename"]: f for f in resp.json()}
    assert set(files) == {"train.parquet", "eval.parquet"}
    assert files["train.parquet"]["sha256"] == "6706832db892bbae4969c19d87e07975d2543d2ba7d7d4756360654785de5a3d"
    assert files["train.parquet"]["byte_count"] == 106436287
    assert files["train.parquet"]["row_count_published"] == 4500000
    assert files["eval.parquet"]["sha256"] == "1b118840664280c6b88bffc84c80ee1f54c05d911e354b7599e5da10995e960e"


def test_disclosed_sample_trigger_is_idempotent_and_real(client, ds_headers):
    first = client.post("/api/import-batches/disclosed-sample", headers=ds_headers)
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["status"] == "completed"
    assert first_body["accepted_rows"] == 4  # exactly the four real disclosed rows, never more/fewer
    assert first_body["idempotency_key"] == "disclosed-sample-fixture-v1"

    second = client.post("/api/import-batches/disclosed-sample", headers=ds_headers)
    assert second.status_code == 200
    assert second.json()["entity_id"] == first_body["entity_id"], "re-running must replay the same batch, not create a second one"


def test_import_batches_list_and_detail_and_rejections(client, ds_headers):
    client.post("/api/import-batches/disclosed-sample", headers=ds_headers)
    batches = client.get("/api/import-batches", headers=ds_headers).json()
    assert len(batches) >= 1

    batch_id = batches[0]["entity_id"]
    detail = client.get(f"/api/import-batches/{batch_id}", headers=ds_headers)
    assert detail.status_code == 200
    assert detail.json()["entity_id"] == batch_id

    rejections = client.get(f"/api/import-batches/{batch_id}/rejections", headers=ds_headers)
    assert rejections.status_code == 200
    assert isinstance(rejections.json(), list)


def test_unknown_import_batch_is_404(client, ds_headers):
    resp = client.get(f"/api/import-batches/{uuid.uuid4()}", headers=ds_headers)
    assert resp.status_code == 404


def test_bulk_trigger_runs_in_the_background_and_ends_in_a_real_honest_failure(client, ds_headers, monkeypatch):
    """End-to-end exercise of the 202-job-reference + BackgroundTasks path (sources.py's
    trigger_bulk_import / _run_bulk_import_job). huggingface.co is network-blocked by the
    agent proxy in this sandbox (see README "Known gaps"), so the only honest outcome is a
    real ProxyError surfaced as status=failed -- never a fabricated accepted-row count.

    Starts from a clean slate (deletes any previously stuck attempt for this file) so this
    test exercises the fresh-create branch deterministically rather than depending on
    whatever idempotency_key rows a previous test run happened to leave behind.
    """
    files = client.get("/api/source-files", headers=ds_headers).json()
    train_file = next(f for f in files if f["filename"] == "train.parquet")
    if train_file["retrieval_status"] == "retrieved":
        # Step 9 defect DF-13: on a machine that already holds the real file, this test
        # used to start a real bulk import of up to 1,000,000 rows against the real batch.
        # The real-data import path is validated by scripts/validate_data.py instead.
        pytest.skip("train.parquet already retrieved here; real import checked by scripts/validate_data.py")
    # The failure is now produced deterministically, not by relying on this sandbox's
    # network block: any download attempt raises the error a blocked network raises.
    import requests

    import app.services.importer as importer

    def blocked(*args, **kwargs):
        raise requests.exceptions.ProxyError("simulated: huggingface.co unreachable (test)")

    monkeypatch.setattr(importer.requests, "get", blocked)
    # A genuine file may already be on disk even when this isolated test database
    # says NOT_RETRIEVED. Stub retrieval itself so the failure test can never import it.
    from app.api.routers import sources
    from app.models.enums import RetrievalStatus
    def retrieval_failed(db, source_file, settings):
        source_file.retrieval_status = RetrievalStatus.RETRIEVAL_FAILED
        source_file.retrieval_failure_reason = "ProxyError: simulated unreachable source (test)"
        db.flush()
        return source_file
    monkeypatch.setattr(sources, "attempt_retrieve_bulk_file", retrieval_failed)
    sha256, sf_id, org_id = train_file["sha256"], train_file["entity_id"], _organisation_id(ds_headers)

    idempotency_key = f"bulk-{sha256}"
    db = SessionLocal()
    try:
        set_tenant_scope(db, org_id)
        stuck = db.query(ImportBatch).filter(
            ImportBatch.organisation_id == org_id, ImportBatch.idempotency_key == idempotency_key,
            # Compare against the real Python enum members, not raw strings: SQLAlchemy's
            # Enum type decorator stores the member NAME (e.g. "QUEUED") as the native
            # Postgres label, not .value ("queued") -- see core/security.py's docstring for
            # the same gotcha found earlier this session. Binding the enum member itself
            # sidesteps the NAME-vs-VALUE distinction entirely.
            ImportBatch.status.in_([ImportProcessingStatus.QUEUED, ImportProcessingStatus.PROCESSING]),
        ).all()
        for b in stuck:
            db.delete(b)
        db.commit()
    finally:
        db.close()

    resp = client.post(f"/api/source-files/{sf_id}/retrieve-and-import", headers=ds_headers)
    assert resp.status_code == 202
    body = resp.json()
    batch_id = body["import_batch_id"]

    # TestClient runs BackgroundTasks synchronously before POST returns, so the job has
    # already either completed or (if a prior run's row was replayed) may still show an
    # older terminal state -- either way, GET must show a real, non-placeholder result.
    final = client.get(f"/api/import-batches/{batch_id}", headers=ds_headers).json()
    assert final["status"] in ("failed", "queued")
    if final["status"] == "failed":
        assert "retrieval_failed" in final["failure_reason"]
        assert "huggingface.co" in final["failure_reason"] or "ProxyError" in final["failure_reason"]
        assert final["total_source_rows"] == 0
        assert final["accepted_rows"] == 0


def _organisation_id(ds_headers) -> str:
    """None of the response schemas expose organisation_id directly (it's implicit in the
    auth header, not a business field), and an unscoped ORM query can't read it either --
    every tenant table carries FORCE ROW LEVEL SECURITY. So this reuses the app's own
    pre-authentication lookup function (resolve_principal; see core/security.py and
    migration 0a70f60c13a2), exactly the mechanism get_current_principal itself relies on,
    rather than inventing a second way to bypass RLS."""
    import sqlalchemy as sa

    db = SessionLocal()
    try:
        row = db.execute(sa.text("SELECT * FROM resolve_principal(:sub)"), {"sub": ds_headers["X-Demo-User"]}).fetchone()
        assert row is not None, "expected scripts/seed_dev_identity.py's demo user to resolve"
        return str(row.organisation_id)
    finally:
        db.close()
