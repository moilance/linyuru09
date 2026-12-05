"""Add append-only PI review decisions for verified research drafts."""

import os
import re

from alembic import op
import sqlalchemy as sa


revision = "0005_p6_review_decisions"
down_revision = "0004_p6_notifications"
branch_labels = None
depends_on = None


def _identifier(value: str, label: str) -> str:
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", value):
        raise RuntimeError(f"{label} must be a lowercase PostgreSQL identifier")
    return f'"{value}"'


def upgrade() -> None:
    op.create_table(
        "review_decisions",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(80), nullable=False),
        sa.Column("job_id", sa.String(40), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("reviewer_id", sa.String(120), nullable=False),
        sa.Column("reviewer_role", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("result_hash", sa.String(64), nullable=False),
    )
    op.create_index("ix_review_decisions_project_id", "review_decisions", ["project_id"])
    op.create_index("ix_review_decisions_job_id", "review_decisions", ["job_id"])

    if op.get_bind().dialect.name != "postgresql":
        return

    runtime_role = _identifier(os.getenv("POSTGRES_RUNTIME_ROLE", "aqua_app").strip(), "POSTGRES_RUNTIME_ROLE")
    op.execute(f"GRANT SELECT, INSERT ON review_decisions TO {runtime_role}")
    op.execute("ALTER TABLE review_decisions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE review_decisions FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS review_decisions_scope ON review_decisions")
    op.execute(
        "CREATE POLICY review_decisions_scope ON review_decisions "
        "USING (current_setting('app.is_worker', true) = 'true' "
        "OR current_setting('app.project_id', true) = '*' "
        "OR project_id = current_setting('app.project_id', true)) "
        "WITH CHECK (current_setting('app.is_worker', true) = 'true' "
        "OR current_setting('app.project_id', true) = '*' "
        "OR project_id = current_setting('app.project_id', true))"
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS review_decisions_scope ON review_decisions")
    op.drop_index("ix_review_decisions_job_id", table_name="review_decisions")
    op.drop_index("ix_review_decisions_project_id", table_name="review_decisions")
    op.drop_table("review_decisions")
