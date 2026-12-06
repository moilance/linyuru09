"""Enforce append-only audit events at PostgreSQL runtime."""

from alembic import op


revision = "0008_p17_audit_append_only"
down_revision = "0007_p16_audit_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(
        """
        CREATE OR REPLACE FUNCTION aqua_audit_events_append_only()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only; UPDATE and DELETE are forbidden';
        END;
        $$;
        """
    )
    op.execute("DROP TRIGGER IF EXISTS audit_events_append_only_trigger ON audit_events")
    op.execute(
        """
        CREATE TRIGGER audit_events_append_only_trigger
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION aqua_audit_events_append_only();
        """
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP TRIGGER IF EXISTS audit_events_append_only_trigger ON audit_events")
    op.execute("DROP FUNCTION IF EXISTS aqua_audit_events_append_only()")
