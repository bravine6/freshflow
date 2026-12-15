"""Principal resolution for local development and password-protected R0 staging.

Staging identity is supplied only by core/staging_auth.py after individual password
verification. X-Demo-User is ignored in that mode; the existing role/RLS checks still
apply. The local development mode below retains the disclosed demo header.

Step 5 leaves the OIDC identity provider unselected (ADR open). Rather than overclaim a
production SSO integration this build cannot actually wire up, local/dev identity works
like this: a request carries `X-Demo-User` (a user_account.external_subject-style login
hint seeded by scripts/seed_dev_identity.py) and FastAPI resolves it to a real
user_account + role_grant row already in the database. There is no password and no
token — this is explicitly a development stand-in, not an authentication system, and it
must never be deployed as-is. See docs/OPERATING_INSTRUCTIONS.md "Known gaps".

Every resolution attempt — success or failure — is appended to audit_record (DQ-001:
"Reject access/commit; audit denial").
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.db import get_db, set_tenant_scope
from app.models.enums import RoleCode


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    organisation_id: uuid.UUID
    display_name: str
    role: RoleCode


# Roles allowed to see admin/Data Scientist tooling (training controls, model registry,
# raw import diagnostics). Buyers and the receiving clerk never see these (Step 7 req:
# "Keep administrator and Data Scientist tools accessible without exposing training
# controls to ordinary buyers").
DATA_SCIENCE_ROLES = {RoleCode.DATA_SCIENTIST, RoleCode.ADMIN}


def get_current_principal(
    request: Request,
    db: Session = Depends(get_db),
    x_demo_user: str | None = Header(default=None, alias="X-Demo-User"),
) -> Principal:
    if get_settings().freshflow_env == "staging":
        x_demo_user = getattr(request.state, "authenticated_subject", None)
    if not x_demo_user:
        record_audit(db, organisation_id=None, actor_user_id=None, action_code="auth.resolve",
                     target_entity_type="user_account", target_entity_id=None, decision="denied",
                     after_state={"reason": "missing X-Demo-User header"})
        db.commit()
        raise HTTPException(status_code=401, detail="No identity presented. This build uses a local dev header "
                                                      "(X-Demo-User) in place of the not-yet-selected OIDC provider.")

    # Look up without tenant scoping first (we don't know the org yet). A plain SELECT
    # here cannot work at all, regardless of intent: user_account/role_grant both carry
    # FORCE ROW LEVEL SECURITY keyed on the very GUC this lookup exists to discover, and
    # freshflow_app has no BYPASSRLS (Step 5 S3) -- proven empirically (see migration
    # 0a70f60c13a2's docstring: an unscoped `SELECT count(*) FROM user_account` as
    # freshflow_app returns 0 even when real rows exist). resolve_principal() is a
    # narrowly-scoped SECURITY DEFINER function (owned by a dedicated NOLOGIN/BYPASSRLS-
    # only role, never connected to directly) that exists for exactly this one
    # pre-authentication lookup; it is the one deliberate, narrowly-scoped exception to
    # "never query without RLS scope set", and it only ever reads user_account/role_grant,
    # never business data.
    row = db.execute(
        text("SELECT * FROM resolve_principal(:sub)"),
        {"sub": x_demo_user},
    ).fetchone()

    if row is None:
        record_audit(db, organisation_id=None, actor_user_id=None, action_code="auth.resolve",
                     target_entity_type="user_account", target_entity_id=None, decision="denied",
                     after_state={"reason": f"no active role_grant for X-Demo-User={x_demo_user!r}"})
        db.commit()
        raise HTTPException(status_code=401, detail=f"Unknown or unauthorised demo user {x_demo_user!r}. "
                                                      "Ask the workspace administrator to provision access.")

    # row.role comes back as the raw Postgres enum label via the resolve_principal()
    # function, which (like every native enum in this schema) stores the Python member's
    # NAME ("DATA_SCIENTIST"), not its .value ("data_scientist") -- the ORM's Enum type
    # decorator normally hides this translation, but this one raw-SQL call bypasses it.
    principal = Principal(user_id=row.user_id, organisation_id=row.organisation_id,
                          display_name=row.display_name, role=RoleCode[row.role])
    set_tenant_scope(db, str(principal.organisation_id))
    record_audit(db, organisation_id=principal.organisation_id, actor_user_id=principal.user_id,
                 action_code="auth.resolve", target_entity_type="user_account",
                 target_entity_id=principal.user_id, decision="allowed")
    return principal


def require_data_science(principal: Principal = Depends(get_current_principal)) -> Principal:
    if principal.role not in DATA_SCIENCE_ROLES:
        raise HTTPException(status_code=403, detail="Training/registry tools are restricted to "
                                                      "Data Scientist and Admin roles.")
    return principal
