"""Invalidate days displaced by SQLite UPDATE OR REPLACE and repair past projections."""
from alembic import op
from app.core.sales_rollup import (
    install_update_guards_v2,
    rebuild_sales,
    uninstall_update_guards_v2,
)

revision = "ef491b2d0768"
down_revision = "dc720c4372b3"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    if conn.dialect.name == "sqlite":
        install_update_guards_v2(conn)
        rebuild_sales(conn)


def downgrade():
    uninstall_update_guards_v2(op.get_bind())
