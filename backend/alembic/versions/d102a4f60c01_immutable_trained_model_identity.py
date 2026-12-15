"""Keep trained artefact identity immutable (DF-010 / FR-010, FR-011)."""
from alembic import op

revision = "d102a4f60c01"
down_revision = "c7d1e2f3a4b5"
branch_labels = None
depends_on = None

def upgrade():
    op.execute("GRANT SELECT ON alembic_version TO freshflow_app")
    op.execute("""
    CREATE FUNCTION protect_trained_model_identity() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF OLD.artefact_uri IS NOT NULL AND (
        NEW.artefact_uri IS DISTINCT FROM OLD.artefact_uri OR
        NEW.config IS DISTINCT FROM OLD.config OR
        NEW.candidate_code IS DISTINCT FROM OLD.candidate_code OR
        NEW.track IS DISTINCT FROM OLD.track OR
        NEW.source_dataset_id IS DISTINCT FROM OLD.source_dataset_id
      ) THEN
        RAISE EXCEPTION 'trained model identity is immutable; register a new model version';
      END IF;
      RETURN NEW;
    END; $$;
    CREATE TRIGGER trained_model_identity BEFORE UPDATE ON model_version
    FOR EACH ROW EXECUTE FUNCTION protect_trained_model_identity();
    """)

def downgrade():
    op.execute("DROP TRIGGER trained_model_identity ON model_version")
    op.execute("DROP FUNCTION protect_trained_model_identity()")
