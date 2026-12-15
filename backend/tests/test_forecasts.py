"""Step 5 S4 "Forecasts". An untrained model_version must resolve to validity=blocked
with its real reason and no values -- never a placeholder number; a trained (promoted)
one serves its real forecast run. Written to hold in either database state (DF-14).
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
    assert first_body["model_version_id"] == mv["entity_id"]
    if mv["eligibility_status"] == "eligible":
        assert first_body["validity"] == "valid"
    else:
        assert first_body["validity"] == "blocked"
        assert first_body["block_reason"] == mv["ineligibility_reason"]

    # Exact replay (same candidate/track => same model_version_id/origin_date) must return
    # the SAME run, not a second row -- Step 5 S4's exact-replay rule.
    second = client.post(
        "/api/forecast-runs", headers=ds_headers,
        json={"candidate_code": "M-01", "track": "S"},
    )
    assert second.status_code == 200
    assert second.json()["entity_id"] == first_body["entity_id"]


def test_blocked_forecast_run_has_no_forecast_values(client, ds_headers):
    """A blocked forecast has zero ForecastValue rows (Step 5 S9), never a guessed number
    standing in for the missing prediction; a valid one has real values."""
    mv = _ensure_model_version(client, ds_headers, "M-01", "S")
    run = client.post("/api/forecast-runs", headers=ds_headers, json={"candidate_code": "M-01", "track": "S"}).json()
    values = client.get(f"/api/forecast-runs/{run['entity_id']}/values", headers=ds_headers)
    assert values.status_code == 200
    if run["validity"] == "valid":
        assert mv["eligibility_status"] == "eligible" and values.json()
    else:
        assert values.json() == []


def test_get_forecast_run_by_id_round_trips(client, ds_headers):
    _ensure_model_version(client, ds_headers, "M-01", "S")
    run = client.post("/api/forecast-runs", headers=ds_headers, json={"candidate_code": "M-01", "track": "S"}).json()
    fetched = client.get(f"/api/forecast-runs/{run['entity_id']}", headers=ds_headers)
    assert fetched.status_code == 200
    assert fetched.json()["entity_id"] == run["entity_id"]
