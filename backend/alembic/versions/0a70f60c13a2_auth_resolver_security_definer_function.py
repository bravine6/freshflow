"""auth resolver security definer function

Revision ID: 0a70f60c13a2
Revises: 555f6447ab8b
Create Date: 2026-12-11 11:46:36.997148

Fixes a real chicken-and-egg bug discovered empirically while building the API layer
(Task #10): app/core/security.py's get_current_principal must look up which
organisation an incoming X-Demo-User belongs to BEFORE it can call set_tenant_scope --
but user_account and role_grant both carry FORCE ROW LEVEL SECURITY policies keyed on
the very GUC this lookup exists to discover, so an ordinary unscoped query run as
freshflow_app (NOSUPERUSER, NOBYPASSRLS by design -- Step 5 S3) returns zero rows no
matter who asks. This was proven directly: a raw `SELECT count(*) FROM user_account` as
freshflow_app with no GUC set returns 0 even though real rows exist.

The fix is the standard, narrowly-scoped pattern for this exact problem: a SECURITY
DEFINER SQL function, owned by a dedicated, NOLOGIN, BYPASSRLS-only role
(freshflow_authresolver) that is never connected to directly and has SELECT on nothing
but user_account/role_grant. freshflow_app is granted EXECUTE on the function alone, not
BYPASSRLS itself, so the blanket "no BYPASSRLS runtime role" design (Step 5 S3) still
holds for every other query in the application. Verified empirically: as freshflow_app
with no GUC set, a direct SELECT on user_account still returns 0 rows, while
SELECT * FROM resolve_principal(...) correctly returns the one matching row.

Prerequisite (one-time, superuser, NOT run by this migration -- freshflow_owner has no
CREATEROLE and cannot create a role itself; see docs/OPERATING_INSTRUCTIONS.md "Known
gaps" for the full bootstrap sequence this belongs to, alongside freshflow_app/
freshflow_owner's own creation):

    CREATE ROLE freshflow_authresolver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS;
    GRANT freshflow_authresolver TO freshflow_owner;
    GRANT USAGE, CREATE ON SCHEMA public TO freshflow_authresolver;

This migration (run as freshflow_owner, now a member of freshflow_authresolver) creates
the function itself, transfers its ownership, and grants the two SELECT privileges and
the one EXECUTE privilege freshflow_authresolver/freshflow_app actually need -- all of
which ARE ordinary, freshflow_owner-executable, reproducible schema operations.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0a70f60c13a2'
down_revision: Union[str, Sequence[str], None] = '555f6447ab8b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("GRANT SELECT ON user_account, role_grant TO freshflow_authresolver;")
    op.execute(
        """
        CREATE FUNCTION resolve_principal(p_external_subject text)
        RETURNS TABLE(user_id uuid, organisation_id uuid, display_name text, role text)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = public
        AS $$
            SELECT u.entity_id, u.organisation_id, u.display_name, g.role::text
            FROM user_account u
            JOIN role_grant g ON g.user_id = u.entity_id AND g.organisation_id = u.organisation_id
            WHERE u.external_subject = p_external_subject AND g.revoked_at IS NULL
            LIMIT 1
        $$;
        """
    )
    op.execute("ALTER FUNCTION resolve_principal(text) OWNER TO freshflow_authresolver;")
    op.execute("GRANT EXECUTE ON FUNCTION resolve_principal(text) TO freshflow_app;")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS resolve_principal(text);")
    op.execute("REVOKE SELECT ON user_account, role_grant FROM freshflow_authresolver;")
