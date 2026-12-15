"""API tests require an explicit disposable database and roll back every test.
The working application's database is never selected implicitly.
"""
from __future__ import annotations
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
for path in (str(BACKEND_DIR), str(REPO_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

import pytest
from sqlalchemy.engine import make_url

TEST_URL = os.environ.get("FRESHFLOW_TEST_DATABASE_URL")
if TEST_URL:
    if "_test" not in (make_url(TEST_URL).database or ""):
        raise RuntimeError("test database name must contain '_test'; working database access refused")
    os.environ["DATABASE_URL"] = TEST_URL

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app.core.db import engine, get_db, set_tenant_scope
from app.main import app
from app.services.importer import ingest_disclosed_sample_fixture
from app.api.routers import sources
from scripts import seed_dev_identity


@pytest.fixture
def client(tmp_path, monkeypatch, request):
    if not TEST_URL:
        pytest.fail("Set FRESHFLOW_TEST_DATABASE_URL to a migrated disposable '_test' database")
    with engine.connect() as connection:
        transaction = connection.begin()

        def new_session():
            return Session(bind=connection, join_transaction_mode="create_savepoint", autoflush=False)

        monkeypatch.setattr(seed_dev_identity, "SessionLocal", new_session)
        monkeypatch.setattr(seed_dev_identity, "MANIFEST_PATH", tmp_path / "test_identity.json")
        monkeypatch.setattr(sources, "SessionLocal", new_session)
        if hasattr(request.node.module, "SessionLocal"):
            monkeypatch.setattr(request.node.module, "SessionLocal", new_session)
        seed_dev_identity.main()
        org_id = seed_dev_identity.load_or_create_org_id()
        with new_session() as db:
            set_tenant_scope(db, str(org_id))
            ingest_disclosed_sample_fixture(db, org_id)
            db.commit()

        def scoped_db():
            with new_session() as db:
                try:
                    yield db
                    db.commit()
                except Exception:
                    db.rollback()
                    raise

        app.dependency_overrides[get_db] = scoped_db
        try:
            with TestClient(app, base_url="http://localhost", backend_options={"use_uvloop": sys.platform != "win32"}) as test_client:
                test_client.qa_session_factory = new_session
                test_client.qa_org_id = org_id
                yield test_client
        finally:
            app.dependency_overrides.pop(get_db, None)
            transaction.rollback()


@pytest.fixture
def ds_headers():
    return {"X-Demo-User": "datascientist@freshflow.local"}


@pytest.fixture
def admin_headers():
    return {"X-Demo-User": "admin@freshflow.local"}


@pytest.fixture
def buyer_headers():
    return {"X-Demo-User": "buyer@freshflow.local"}


@pytest.fixture
def unknown_headers():
    return {"X-Demo-User": "nobody-at-all@freshflow.local"}
