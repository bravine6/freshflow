"""Step 5 S4 "Experiments and model registry". POST /model-versions/assess is the cheap
bookkeeping check (Task #9's register_candidates), not the heavy CMP-06 training step --
see registry.py's module docstring. These tests assert the real, currently-honest
outcome (every candidate/track combination INELIGIBLE, for two distinct, correct
reasons) rather than a placeholder or guessed result.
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
    # Real, currently-true facts about the one real series on file (store0/product38):
    # only 2 contiguous observed days against a 77-day EXP-001 minimum, and zero
    # availability_observation rows at all -- two different, specific, correct reasons,
    # not one generic "ineligible" message reused for both tracks.
    assert tracks["S"]["eligible"] is False
    assert "insufficient_history" in tracks["S"]["reason"]
    assert tracks["A"]["eligible"] is False
    assert "no_availability_data" in tracks["A"]["reason"]


def test_all_registered_candidates_cover_the_full_exp001_grid(client, ds_headers):
    client.post("/api/model-versions/assess", headers=ds_headers)
    versions = client.get("/api/model-versions", headers=ds_headers).json()
    seen = {(v["candidate_code"], v["track"]) for v in versions}
    assert seen == {(c, t) for c in EXPECTED_CANDIDATES for t in EXPECTED_TRACKS}
    for v in versions:
        # No candidate may be silently marked eligible/trained without a real, reloadable
        # artefact -- given the real data gap, every one of these must currently be
        # ineligible with a real reason attached, never a fabricated pass.
        assert v["eligibility_status"] == "ineligible"
        assert v["ineligibility_reason"]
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
