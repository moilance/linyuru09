"""Create a least-privilege PostgreSQL runtime role for RLS enforcement."""

from __future__ import annotations

import os
import re

from alembic import op


revision = "0003_p3_runtime_role"
down_revision = "0002_p3_infrastructure"
branch_labels = None
depends_on = None


def _identifier(value: str, label: str) -> str:
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", value):
        raise RuntimeError(f"{label} must be a lowercase PostgreSQL identifier")
    return f'"{value}"'


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    role = os.getenv("POSTGRES_RUNTIME_ROLE", "aqua_app").strip()
    password = os.getenv("POSTGRES_RUNTIME_PASSWORD")
    if not password:
        raise RuntimeError("POSTGRES_RUNTIME_PASSWORD must be supplied by the migration environment")
    role_sql = _identifier(role, "POSTGRES_RUNTIME_ROLE")
    escaped_role = role.replace("'", "''")
    escaped_password = password.replace("'", "''")
    admin_role = bind.exec_driver_sql("SELECT current_user").scalar_one()
    database_name = bind.exec_driver_sql("SELECT current_database()").scalar_one()
    admin_role_sql = _identifier(str(admin_role), "current_user")
    database_sql = _identifier(str(database_name), "current_database")

    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{escaped_role}') THEN
                CREATE ROLE {role_sql} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT PASSWORD '{escaped_password}';
            ELSE
                ALTER ROLE {role_sql} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT PASSWORD '{escaped_password}';
            END IF;
        END
        $$;
        """
    )
    op.execute(f"GRANT CONNECT ON DATABASE {database_sql} TO {role_sql}")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {role_sql}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role_sql}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role_sql}")
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE {admin_role_sql} IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role_sql}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE {admin_role_sql} IN SCHEMA public "
        f"GRANT USAGE, SELECT ON SEQUENCES TO {role_sql}"
    )

    # Protect against accidental use of the migration owner for API traffic.
    # The non-superuser runtime role remains subject to these policies.
    for table in (
        "projects", "farms", "ponds", "cycles", "studies", "devices",
        "source_artifacts", "import_batches", "observations", "qc_flags",
        "dataset_snapshots", "analysis_jobs",
    ):
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    role = os.getenv("POSTGRES_RUNTIME_ROLE", "aqua_app").strip()
    op.execute(f"DROP OWNED BY {_identifier(role, 'POSTGRES_RUNTIME_ROLE')}")
    op.execute(f"DROP ROLE IF EXISTS {_identifier(role, 'POSTGRES_RUNTIME_ROLE')}")
