"""Install transactional invalidation for SQLite read models."""
from alembic import op
from app.core.analytics_cache import SOURCES, install_revision_v1

revision = "b9c4a7615d02"
down_revision = "94f16c073a21"
branch_labels = None
depends_on = None


def upgrade():
    install_revision_v1(op.get_bind())


def downgrade():
    conn = op.get_bind()
    if conn.dialect.name == "sqlite":
        for table in SOURCES:
            for action in ("insert", "update", "delete"):
                conn.exec_driver_sql(f"DROP TRIGGER IF EXISTS analytics_{table}_{action}")
        conn.exec_driver_sql("DROP TABLE IF EXISTS analytics_revision")
