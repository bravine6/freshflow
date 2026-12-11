"""Shared pytest fixtures for the backend API test suite.

Scope and a disclosed limitation: these tests run the FastAPI app with
Starlette's TestClient directly against the real development PostgreSQL
database (the same one scripts/run_import.py, scripts/run_training.py and
scripts/seed_dev_identity.py have already populated) -- there is no separate,
ephemeral test database or transactional rollback-per-test harness in this
environment. That is a genuine gap against NFR-level "isolated test
environment" good practice, not a hidden one: it is written here explicitly
rather than silently assumed. Because of it, every test below is written to
be safe to run against real, already-seeded state and to be safe to re-run:
either pure reads, or mutations that are themselves idempotent (the same
disclosed-sample trigger, bulk-import trigger, registry-assess and
forecast-request operations already proven idempotent in ml/tests and via
scripts/run_import.py / scripts/run_training.py). No test deletes or mutates
pre-existing rows it does not itself own, and none of them assert on exact
row *counts* in a way a prior run could invalidate -- only on real, stable
facts (status codes, RBAC outcomes, honest failure reasons, schema shape).
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
for p in (str(BACKEND_DIR), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest
from fastapi.testclient import TestClient

from app.main import app

DS_HEADERS = {"X-Demo-User": "datascientist@freshflow.local"}
ADMIN_HEADERS = {"X-Demo-User": "admin@freshflow.local"}
BUYER_HEADERS = {"X-Demo-User": "buyer@freshflow.local"}
UNKNOWN_HEADERS = {"X-Demo-User": "nobody-at-all@freshflow.local"}


@pytest.fixture(scope="session")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="session")
def ds_headers() -> dict[str, str]:
    return DS_HEADERS


@pytest.fixture(scope="session")
def admin_headers() -> dict[str, str]:
    return ADMIN_HEADERS


@pytest.fixture(scope="session")
def buyer_headers() -> dict[str, str]:
    return BUYER_HEADERS


@pytest.fixture(scope="session")
def unknown_headers() -> dict[str, str]:
    return UNKNOWN_HEADERS
