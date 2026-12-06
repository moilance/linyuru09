"""Add project-scoped dead-letter quarantine records for P35."""

from __future__ import annotations

import os
import re

from alembic import op
import sqlalchemy as sa


revision = "0009_p35_dead_letters"
down_revision = "0008_p17_audit_append_only"
branch_labels = None
depends_on = None


def _identifier(value: str, label: str) -> str:
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", value):
        raise RuntimeError(f"{label} must be a lowercase PostgreSQL identifier")
    return f'"{value}"'


def upgrade() -> None:
    op.create_table(
        "job_dead_letters",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(80), nullable=False),
        sa.Column("job_id", sa.String(40), nullable=False, unique=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="OPEN"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payload_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.Column("resolved_at", sa.String(40)),
    )
    op.create_index("ix_job_dead_letters_project_id", "job_dead_letters", ["project_id"])
    op.create_index("ix_job_dead_letters_job_id", "job_dead_letters", ["job_id"])
    op.create_index("ix_job_dead_letters_status", "job_dead_letters", ["status"])

    if op.get_bind().dialect.name != "postgresql":
        return

    runtime_role = _identifier(os.getenv("POSTGRES_RUNTIME_ROLE", "aqua_app").strip(), "POSTGRES_RUNTIME_ROLE")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON job_dead_letters TO {runtime_role}")
    op.execute("ALTER TABLE job_dead_letters ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE job_dead_letters FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS job_dead_letters_scope ON job_dead_letters")
    op.execute(
        "CREATE POLICY job_dead_letters_scope ON job_dead_letters "
        "USING (current_setting('app.is_worker', true) = 'true' "
        "OR current_setting('app.project_id', true) = '*' "
        "OR project_id = current_setting('app.project_id', true)) "
        "WITH CHECK (current_setting('app.is_worker', true) = 'true' "
        "OR current_setting('app.project_id', true) = '*' "
        "OR project_id = current_setting('app.project_id', true))"
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS job_dead_letters_scope ON job_dead_letters")
    op.drop_index("ix_job_dead_letters_status", table_name="job_dead_letters")
    op.drop_index("ix_job_dead_letters_job_id", table_name="job_dead_letters")
    op.drop_index("ix_job_dead_letters_project_id", table_name="job_dead_letters")
    op.drop_table("job_dead_letters")
