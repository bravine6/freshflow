"""Shared FastAPI dependencies for the API routers. Re-exports the identity dependencies
from core/security.py so routers import from one place, plus small pagination helpers.

Role note: Step 5 S3 names a separate "data operator" role for import/mapping work,
distinct from "Data Scientist". The role_code enum actually migrated and seeded this
session (app/models/enums.py RoleCode) has only buyer/manager/data_scientist/admin/
receiving_clerk -- no standalone data-operator role was provisioned. Rather than silently
drop the requirement, this is a disclosed simplification: import/mapping endpoints below
reuse require_data_science (data_scientist or admin), the same as model-registry
endpoints. Adding a dedicated role is a real, visible follow-up (see
docs/OPERATING_INSTRUCTIONS.md "Known gaps"), not something papered over here.
"""
from __future__ import annotations

from app.core.security import Principal, get_current_principal, require_data_science  # noqa: F401

DEFAULT_PAGE_LIMIT = 50
MAX_PAGE_LIMIT = 500


def clamp_limit(limit: int) -> int:
    return max(1, min(limit, MAX_PAGE_LIMIT))
