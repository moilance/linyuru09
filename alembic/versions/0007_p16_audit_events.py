"""Add project-scoped append-only audit events for P16 governance tracing."""

from __future__ import annotations

import os
import re

from alembic import op
import sqlalchemy as sa


revision = "0007_p16_audit_events"
down_revision = "0006_p6_revision_links"
branch_labels = None
depends_on = None


def _identifier(value: str, label: str) -> str:
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", value):
        raise RuntimeError(f"{label} must be a lowercase PostgreSQL identifier")
    return f'"{value}"'


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(80), nullable=False),
        sa.Column("actor_id", sa.String(120), nullable=False),
        sa.Column("actor_role", sa.String(40), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("resource_type", sa.String(80), nullable=False),
        sa.Column("resource_id", sa.String(160), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
    )
    op.create_index("ix_audit_events_project_id", "audit_events", ["project_id"])
    op.create_index("ix_audit_events_action", "audit_events", ["action"])
    op.create_index("ix_audit_events_created_at", "audit_events", ["created_at"])

    if op.get_bind().dialect.name != "postgresql":
        return

    runtime_role = _identifier(os.getenv("POSTGRES_RUNTIME_ROLE", "aqua_app").strip(), "POSTGRES_RUNTIME_ROLE")
    op.execute(f"GRANT SELECT, INSERT ON audit_events TO {runtime_role}")
    op.execute("ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_events FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS audit_events_scope ON audit_events")
    op.execute(
        "CREATE POLICY audit_events_scope ON audit_events "
        "USING (current_setting('app.is_worker', true) = 'true' "
        "OR current_setting('app.project_id', true) = '*' "
        "OR project_id = current_setting('app.project_id', true)) "
        "WITH CHECK (current_setting('app.is_worker', true) = 'true' "
        "OR current_setting('app.project_id', true) = '*' "
        "OR project_id = current_setting('app.project_id', true))"
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS audit_events_scope ON audit_events")
    op.drop_index("ix_audit_events_created_at", table_name="audit_events")
    op.drop_index("ix_audit_events_action", table_name="audit_events")
    op.drop_index("ix_audit_events_project_id", table_name="audit_events")
    op.drop_table("audit_events")
