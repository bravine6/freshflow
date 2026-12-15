"""sales_observation natural key treats NULL hour_index as equal

Daily sales rows carry hour_index = NULL. PostgreSQL unique constraints treat NULLs
as distinct by default, so uq_sales_observation_natural_key never matched a re-imported
daily row and ON CONFLICT DO NOTHING could not de-duplicate it: re-running a bulk import
would have silently doubled every daily observation. NULLS NOT DISTINCT (PostgreSQL 15+;
this project requires 16) makes the constraint match as the idempotency design intended.

Any exact duplicates already present are removed first (keeping one row per natural key),
since the stricter constraint cannot be created over them.

Revision ID: c7d1e2f3a4b5
Revises: b5a3b2a4eccf
"""
from alembic import op

revision = "c7d1e2f3a4b5"
down_revision = "b5a3b2a4eccf"
branch_labels = None
depends_on = None

KEY = "organisation_id, source_file_id, series_id, event_date, grain, hour_index"


def upgrade() -> None:
    # The table uses FORCE ROW LEVEL SECURITY, which applies to its owner too; without a
    # tenant scope set, the DELETE below would see zero rows and remove nothing. Lift it
    # for this one statement and restore it immediately, inside the same transaction.
    op.execute("ALTER TABLE sales_observation NO FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        DELETE FROM sales_observation a
        USING sales_observation b
        WHERE a.ctid > b.ctid
          AND (a.organisation_id, a.source_file_id, a.series_id, a.event_date, a.grain)
              = (b.organisation_id, b.source_file_id, b.series_id, b.event_date, b.grain)
          AND a.hour_index IS NOT DISTINCT FROM b.hour_index
        """
    )
    op.execute("ALTER TABLE sales_observation FORCE ROW LEVEL SECURITY")
    op.drop_constraint("uq_sales_observation_natural_key", "sales_observation", type_="unique")
    op.execute(
        f"ALTER TABLE sales_observation ADD CONSTRAINT uq_sales_observation_natural_key "
        f"UNIQUE NULLS NOT DISTINCT ({KEY})"
    )


def downgrade() -> None:
    op.drop_constraint("uq_sales_observation_natural_key", "sales_observation", type_="unique")
    op.execute(f"ALTER TABLE sales_observation ADD CONSTRAINT uq_sales_observation_natural_key UNIQUE ({KEY})")
