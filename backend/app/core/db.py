from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

_settings = get_settings()

# Runtime engine uses the least-privilege app role (freshflow_app): NOSUPERUSER, NOBYPASSRLS.
engine = create_engine(_settings.database_url, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

# Migration/owner engine is used ONLY by Alembic (see backend/alembic/env.py), never by the
# request path, so request-scoped code can never bypass RLS by using the owner role.
owner_engine = create_engine(_settings.database_owner_url, pool_pre_ping=True, future=True)


def set_tenant_scope(session: Session, organisation_id: str | None) -> None:
    """Set the per-connection GUC that RLS policies key off. Must be called within the
    same transaction as the subsequent queries, AND AGAIN after every `session.commit()`
    (or rollback) if the same session is reused afterward — `SET LOCAL`/`set_config(...,
    true)` is scoped to one transaction, and `commit()` ends that transaction, so the next
    one starts unscoped (RLS then hides every row, which looks like "everything vanished"
    rather than an error). The FastAPI request path is unaffected: one request uses one
    transaction via `get_db()` and never calls commit mid-request. CLI scripts that commit
    more than once per session (see scripts/run_import.py) must call this again after each
    commit.

    Postgres's `SET` statement does not accept bound parameters (`SET LOCAL x = $1` is a
    syntax error), so this uses `set_config(..., is_local=true)` instead, which is
    functionally identical to `SET LOCAL` but is a normal function call and therefore
    accepts a bind parameter safely — no string interpolation of the org id into SQL.
    """
    session.execute(text("SELECT set_config('freshflow.organisation_id', :org, true)"), {"org": organisation_id or ""})


def get_db() -> Generator[Session, None, None]:
    """One request = one transaction (see set_tenant_scope's docstring): commit on a clean
    return so a GET-only request still persists anything flushed along the way (e.g. the
    allowed-auth audit row from get_current_principal, which only flushes, trusting this
    generator to commit); roll back on any exception so a denied or failed request can
    never leave a partial write committed (Step 5 S4: "Never make a denied or failed
    mutation look committed"). The two explicit `db.commit()` calls in
    get_current_principal's denial branches already persist those audit rows themselves
    before raising, so the rollback here on that path has nothing left to undo."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
