"""Step 5 S4 "Canonical facts" read side: GET /series and GET /series/{id}/observations.
Exercised against the real disclosed-sample series (store0/product38) rather than
fixtures -- there is nothing synthetic in this table by design (see
ml/pipeline/disclosed_sample.py and services/importer.py's quarantine-on-mismatch path).
"""
from __future__ import annotations

import uuid


def test_series_requires_data_science_role(client, buyer_headers):
    assert client.get("/api/series", headers=buyer_headers).status_code == 403


def test_list_series_returns_the_real_disclosed_sample_series(client, ds_headers):
    resp = client.get("/api/series", headers=ds_headers)
    assert resp.status_code == 200
    series = resp.json()
    assert len(series) >= 1
    s = series[0]
    assert s["encoded_store_ref"] and s["encoded_product_ref"]
    assert s["first_observed_date"] <= s["last_observed_date"]


def test_series_observations_are_the_real_disclosed_rows(client, ds_headers):
    series = client.get("/api/series", headers=ds_headers).json()
    assert series, "expected at least the real disclosed-sample series to be on file"
    series_id = series[0]["entity_id"]

    obs = client.get(f"/api/series/{series_id}/observations", headers=ds_headers).json()
    assert len(obs) >= 1
    for row in obs:
        # Every disclosed observation must carry a real source_row_locator traceable back
        # to train.parquet/eval.parquet -- never a synthetic or blank provenance pointer.
        assert row["source_row_locator"]
        assert row["unit_label"]
        assert row["sale_amount_source_scale"] >= 0


def test_unknown_series_id_is_404(client, ds_headers):
    resp = client.get(f"/api/series/{uuid.uuid4()}/observations", headers=ds_headers)
    assert resp.status_code == 404
