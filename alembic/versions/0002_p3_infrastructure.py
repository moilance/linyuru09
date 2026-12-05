"""P3 outbox, leader lease, worker attempts and PostgreSQL RLS."""

from alembic import op
import sqlalchemy as sa


revision = "0002_p3_infrastructure"
down_revision = "0001_p1_intake"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "job_outbox",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("job_id", sa.String(40), nullable=False, unique=True),
        sa.Column("task_name", sa.String(160), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.String(40), nullable=False),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("dispatched_at", sa.String(40)),
    )
    op.create_index("ix_job_outbox_job_id", "job_outbox", ["job_id"])
    op.create_index("ix_job_outbox_status", "job_outbox", ["status"])
    op.create_table(
        "scheduler_leases",
        sa.Column("name", sa.String(120), primary_key=True),
        sa.Column("holder_id", sa.String(160), nullable=False),
        sa.Column("lease_until", sa.String(40), nullable=False),
        sa.Column("heartbeat_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_table(
        "job_attempts",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("job_id", sa.String(40), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("worker_id", sa.String(160), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("started_at", sa.String(40), nullable=False),
        sa.Column("heartbeat_at", sa.String(40)),
        sa.Column("finished_at", sa.String(40)),
        sa.Column("error_message", sa.Text()),
    )
    op.create_index("ix_job_attempts_job_id", "job_attempts", ["job_id"])

    if op.get_bind().dialect.name != "postgresql":
        return

    project_tables = ("farms", "studies", "devices", "source_artifacts", "import_batches", "observations", "qc_flags", "dataset_snapshots", "analysis_jobs")
    op.execute("ALTER TABLE projects ENABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS projects_scope ON projects")
    op.execute("CREATE POLICY projects_scope ON projects USING (current_setting('app.is_worker', true) = 'true' OR current_setting('app.project_id', true) = '*' OR id = current_setting('app.project_id', true))")
    for table in project_tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS {table}_scope ON {table}")
        op.execute(f"CREATE POLICY {table}_scope ON {table} USING (current_setting('app.is_worker', true) = 'true' OR current_setting('app.project_id', true) = '*' OR project_id = current_setting('app.project_id', true))")
    op.execute("ALTER TABLE ponds ENABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS ponds_scope ON ponds")
    op.execute("CREATE POLICY ponds_scope ON ponds USING (current_setting('app.is_worker', true) = 'true' OR EXISTS (SELECT 1 FROM farms WHERE farms.id = ponds.farm_id AND farms.project_id = current_setting('app.project_id', true)))")
    op.execute("ALTER TABLE cycles ENABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS cycles_scope ON cycles")
    op.execute("CREATE POLICY cycles_scope ON cycles USING (current_setting('app.is_worker', true) = 'true' OR EXISTS (SELECT 1 FROM ponds JOIN farms ON farms.id = ponds.farm_id WHERE ponds.id = cycles.pond_id AND farms.project_id = current_setting('app.project_id', true)))")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table in ("cycles", "ponds", "analysis_jobs", "dataset_snapshots", "qc_flags", "observations", "import_batches", "source_artifacts", "devices", "studies", "farms", "projects"):
            op.execute(f"DROP POLICY IF EXISTS {table}_scope ON {table}")
    op.drop_index("ix_job_attempts_job_id", table_name="job_attempts")
    op.drop_table("job_attempts")
    op.drop_table("scheduler_leases")
    op.drop_index("ix_job_outbox_status", table_name="job_outbox")
    op.drop_index("ix_job_outbox_job_id", table_name="job_outbox")
    op.drop_table("job_outbox")
