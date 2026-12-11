"""row level security policies and app role grants

Implements the Step 5 architecture decision "non-owner/non-superuser runtime roles, no
BYPASSRLS, FORCE ROW LEVEL SECURITY" (CMP-09) and the Step 6 S4 rule that "the service
derives tenant ... scope from current authenticated grants. It does not trust a
caller-provided tenant ID ... PostgreSQL row policies ... enforce the same scope."

The GUC `freshflow.organisation_id` is set with `SET LOCAL` by the API/service layer for
every request (see app/core/db.py:set_tenant_scope), scoped to a single transaction. It is
never accepted as a request parameter.

Revision ID: 09f14f4084d7
Revises: 7e3a15fadd86
Create Date: 2026-12-11 10:58:47.225138

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '09f14f4084d7'
down_revision: Union[str, Sequence[str], None] = '7e3a15fadd86'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# All 37 entities except `organisation` (the tenant root, which has no organisation_id
# column and is scoped on its own entity_id instead).
TENANT_TABLES = [
    "user_account", "role_grant", "source_dataset", "source_file", "import_batch",
    "import_rejection", "series", "transformation_version", "store", "product_master",
    "supplier", "unit_conversion", "supplier_product_term", "business_setting_version",
    "planned_promotion", "stock_lot", "stock_allocation", "inventory_movement",
    "inventory_count", "stock_reconciliation", "incoming_order_line", "external_order_event",
    "receipt_line", "waste_event", "sales_observation", "availability_observation",
    "model_version", "model_evaluation", "forecast_run", "forecast_value",
    "recommendation_version", "recommendation_line", "approval", "override",
    "export_event", "audit_record",
]

ALL_TABLES = TENANT_TABLES + ["organisation"]


def upgrade() -> None:
    # The runtime app role may touch data, never schema.
    for table in ALL_TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO freshflow_app")

    # organisation: scoped on its own entity_id. FORCE RLS means even the owner role is
    # bound by this policy (no BYPASSRLS was granted to either role).
    op.execute("ALTER TABLE organisation ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organisation FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY organisation_tenant_isolation ON organisation
        USING (entity_id::text = current_setting('freshflow.organisation_id', true))
        WITH CHECK (entity_id::text = current_setting('freshflow.organisation_id', true))
        """
    )

    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
            USING (organisation_id::text = current_setting('freshflow.organisation_id', true))
            WITH CHECK (organisation_id::text = current_setting('freshflow.organisation_id', true))
            """
        )


def downgrade() -> None:
    for table in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.execute("DROP POLICY IF EXISTS organisation_tenant_isolation ON organisation")
    op.execute("ALTER TABLE organisation NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organisation DISABLE ROW LEVEL SECURITY")

    for table in ALL_TABLES:
        op.execute(f"REVOKE SELECT, INSERT, UPDATE, DELETE ON {table} FROM freshflow_app")
