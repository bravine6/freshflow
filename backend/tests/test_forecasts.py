"""Step 5 S4 "Forecasts". Every model_version in this deployment is currently INELIGIBLE
(test_registry.py), so every real request through this router must honestly resolve to
validity=blocked with a real reason and a null value -- never a placeholder number.
"""
from __future__ import annotations


def _ensure_model_version(client, ds_headers, candidate_code="M-01", track="S"):
    client.post("/api/model-versions/assess", headers=ds_headers)
    versions = client.get("/api/model-versions", headers=ds_headers).json()
    matches = [v for v in versions if v["candidate_code"] == candidate_code and v["track"] == track]
    assert matches, f"expected {candidate_code}/{track} to be registered by assess"
    return matches[0]


def test_forecasts_require_data_science_role(client, buyer_headers):
    assert client.get("/api/forecast-runs", headers=buyer_headers).status_code == 403


def test_request_forecast_for_unregistered_candidate_is_404(client, ds_headers):
    resp = client.post(
        "/api/forecast-runs", headers=ds_headers,
        json={"candidate_code": "M-99", "track": "S"},
    )
    assert resp.status_code == 404


def test_request_forecast_honestly_blocks_and_replay_is_idempotent(client, ds_headers):
    mv = _ensure_model_version(client, ds_headers, "M-01", "S")

    first = client.post(
        "/api/forecast-runs", headers=ds_headers,
        json={"candidate_code": "M-01", "track": "S"},
    )
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["validity"] == "blocked"
    assert first_body["block_reason"] == mv["ineligibility_reason"]
    assert first_body["model_version_id"] == mv["entity_id"]

    # Exact replay (same candidate/track => same model_version_id/origin_date) must return
    # the SAME run, not a second row -- Step 5 S4's exact-replay rule.
    second = client.post(
        "/api/forecast-runs", headers=ds_headers,
        json={"candidate_code": "M-01", "track": "S"},
    )
    assert second.status_code == 200
    assert second.json()["entity_id"] == first_body["entity_id"]


def test_blocked_forecast_run_has_no_forecast_values(client, ds_headers):
    """A normal read of a blocked forecast returns its explicit business state and null
    value (Step 5 architecture doc, S9) -- there must be zero ForecastValue rows, never a
    guessed or interpolated number standing in for the missing prediction."""
    _ensure_model_version(client, ds_headers, "M-01", "S")
    run = client.post("/api/forecast-runs", headers=ds_headers, json={"candidate_code": "M-01", "track": "S"}).json()
    values = client.get(f"/api/forecast-runs/{run['entity_id']}/values", headers=ds_headers)
    assert values.status_code == 200
    assert values.json() == []


def test_get_forecast_run_by_id_round_trips(client, ds_headers):
    _ensure_model_version(client, ds_headers, "M-01", "S")
    run = client.post("/api/forecast-runs", headers=ds_headers, json={"candidate_code": "M-01", "track": "S"}).json()
    fetched = client.get(f"/api/forecast-runs/{run['entity_id']}", headers=ds_headers)
    assert fetched.status_code == 200
    assert fetched.json()["entity_id"] == run["entity_id"]
