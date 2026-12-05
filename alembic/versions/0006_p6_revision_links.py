"""Add immutable analysis-job revision links for returned research drafts."""

from alembic import op
import sqlalchemy as sa


revision = "0006_p6_revision_links"
down_revision = "0005_p6_review_decisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("analysis_jobs", sa.Column("revision_of_job_id", sa.String(40), nullable=True))
    op.add_column("analysis_jobs", sa.Column("revision_no", sa.Integer(), nullable=False, server_default=sa.text("1")))
    op.add_column("analysis_jobs", sa.Column("revision_note", sa.Text(), nullable=True))
    op.create_index("ix_analysis_jobs_revision_of_job_id", "analysis_jobs", ["revision_of_job_id"])


def downgrade() -> None:
    op.drop_index("ix_analysis_jobs_revision_of_job_id", table_name="analysis_jobs")
    op.drop_column("analysis_jobs", "revision_note")
    op.drop_column("analysis_jobs", "revision_no")
    op.drop_column("analysis_jobs", "revision_of_job_id")
