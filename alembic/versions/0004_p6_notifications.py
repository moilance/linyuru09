"""Add the project-scoped database notification center."""

import os
import re

from alembic import op
import sqlalchemy as sa


revision = "0004_p6_notifications"
down_revision = "0003_p3_runtime_role"
branch_labels = None
depends_on = None


def _identifier(value: str, label: str) -> str:
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", value):
        raise RuntimeError(f"{label} must be a lowercase PostgreSQL identifier")
    return f'"{value}"'


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(80), nullable=False),
        sa.Column("job_id", sa.String(40), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="UNREAD"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("read_at", sa.String(40)),
        sa.Column("payload_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.UniqueConstraint("job_id", "kind", name="uq_notification_job_kind"),
    )
    op.create_index("ix_notifications_project_id", "notifications", ["project_id"])
    op.create_index("ix_notifications_job_id", "notifications", ["job_id"])
    op.create_index("ix_notifications_status", "notifications", ["status"])

    if op.get_bind().dialect.name != "postgresql":
        return

    runtime_role = _identifier(os.getenv("POSTGRES_RUNTIME_ROLE", "aqua_app").strip(), "POSTGRES_RUNTIME_ROLE")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON notifications TO {runtime_role}")
    op.execute("ALTER TABLE notifications ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE notifications FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS notifications_scope ON notifications")
    op.execute(
        "CREATE POLICY notifications_scope ON notifications "
        "USING (current_setting('app.is_worker', true) = 'true' "
        "OR current_setting('app.project_id', true) = '*' "
        "OR project_id = current_setting('app.project_id', true)) "
        "WITH CHECK (current_setting('app.is_worker', true) = 'true' "
        "OR current_setting('app.project_id', true) = '*' "
        "OR project_id = current_setting('app.project_id', true))"
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS notifications_scope ON notifications")
    op.drop_index("ix_notifications_status", table_name="notifications")
    op.drop_index("ix_notifications_job_id", table_name="notifications")
    op.drop_index("ix_notifications_project_id", table_name="notifications")
    op.drop_table("notifications")
