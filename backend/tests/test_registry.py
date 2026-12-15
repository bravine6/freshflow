"""Step 5 S4 "Experiments and model registry". POST /model-versions/assess is the cheap
bookkeeping check (Task #9's register_candidates), not the heavy CMP-06 training step --
see registry.py's module docstring. These tests assert invariants that hold in ANY
honest database state (Step 9 defect DF-14: they used to assume the build workspace's
untrained 4-row state and failed on a database with a trained run): an eligible version
always has a reloadable artefact, an ineligible one always has a specific reason, and
track A is never eligible in this build.
"""
from __future__ import annotations

import uuid

EXPECTED_CANDIDATES = {"M-01", "M-02", "M-03", "M-04"}
EXPECTED_TRACKS = {"S", "A"}


def test_model_versions_requires_data_science_role(client, buyer_headers):
    assert client.get("/api/model-versions", headers=buyer_headers).status_code == 403


def test_assess_is_idempotent(client, ds_headers):
    """Running assess twice in a row must not create duplicate rows the second time --
    register_candidates' own create-if-absent loop is the thing under test here, exercised
    through the real endpoint rather than by calling the service function directly."""
    first = client.post("/api/model-versions/assess", headers=ds_headers)
    assert first.status_code == 200
    second = client.post("/api/model-versions/assess", headers=ds_headers)
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["created"] == 0, "a second assess call must skip every already-registered candidate"
    assert second_body["skipped"] >= 1


def test_assess_reports_the_real_per_track_eligibility_reasons(client, ds_headers):
    resp = client.post("/api/model-versions/assess", headers=ds_headers)
    assert resp.status_code == 200
    body = resp.json()
    tracks = {te["track"]: te for te in body["track_eligibility"]}
    assert set(tracks) == EXPECTED_TRACKS
    # Whatever the data, each track carries its own specific reason, never a generic one.
    if not tracks["S"]["eligible"]:
        assert tracks["S"]["reason"].startswith(("insufficient_history", "no_real_series", "no_series")), tracks["S"]["reason"]
    assert tracks["A"]["eligible"] is False
    assert tracks["A"]["reason"].startswith(("no_availability_data", "target_not_built")), tracks["A"]["reason"]


def test_all_registered_candidates_cover_the_full_exp001_grid(client, ds_headers):
    client.post("/api/model-versions/assess", headers=ds_headers)
    versions = client.get("/api/model-versions", headers=ds_headers).json()
    seen = {(v["candidate_code"], v["track"]) for v in versions}
    assert seen == {(c, t) for c in EXPECTED_CANDIDATES for t in EXPECTED_TRACKS}
    for v in versions:
        # Never marked eligible without a saved, reload-checked artefact; never ineligible
        # without a specific reason; track A is not trainable in this build.
        if v["eligibility_status"] == "eligible":
            assert v["artefact_uri"], v
            assert v["track"] == "S"
        else:
            assert v["ineligibility_reason"], v
            assert v["artefact_uri"] is None


def test_get_single_model_version_round_trips(client, ds_headers):
    client.post("/api/model-versions/assess", headers=ds_headers)
    versions = client.get("/api/model-versions", headers=ds_headers).json()
    assert versions
    one = client.get(f"/api/model-versions/{versions[0]['entity_id']}", headers=ds_headers)
    assert one.status_code == 200
    assert one.json()["entity_id"] == versions[0]["entity_id"]


def test_unknown_model_version_id_is_404(client, ds_headers):
    resp = client.get(f"/api/model-versions/{uuid.uuid4()}", headers=ds_headers)
    assert resp.status_code == 404
