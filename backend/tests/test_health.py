"""/health/live and /health/ready are unauthenticated process/dependency probes;
/health/pipeline is the protected, scope-aware diagnostic view (Step 5 S9)."""
from __future__ import annotations


def test_liveness_is_unauthenticated_and_true(client):
    resp = client.get("/api/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"live": True}


def test_readiness_is_unauthenticated_and_checks_the_real_database(client):
    resp = client.get("/api/health/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ready"] is True
    assert body["database"] == "ok"


def test_pipeline_health_requires_data_science_role(client, buyer_headers):
    assert client.get("/api/health/pipeline", headers=buyer_headers).status_code == 403


def test_pipeline_health_reports_real_state(client, ds_headers):
    resp = client.get("/api/health/pipeline", headers=ds_headers)
    assert resp.status_code == 200
    body = resp.json()
    # organisation_id, source_file_retrieval and model_eligibility_counts must be real,
    # populated facts about THIS deployment's actual DB state -- never placeholders.
    assert body["organisation_id"]
    assert isinstance(body["source_file_retrieval"], dict)
    assert isinstance(body["model_eligibility_counts"], dict)
    # No trading calendar has ever been confirmed in R0 (EVD-002) -- must stay honestly false.
    assert body["trading_calendar_configured"] is False
    assert "EVD-002" in body["time_to_cutoff_note"]
