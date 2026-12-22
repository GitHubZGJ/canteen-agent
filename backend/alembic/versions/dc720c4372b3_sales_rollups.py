"""Transactional daily sales and hourly order summaries for SQLite."""
from alembic import op
from app.core.sales_rollup import install_sales_v1, uninstall_sales_v1

revision = "dc720c4372b3"
down_revision = "cc78b80e114e"
branch_labels = None
depends_on = None


def upgrade():
    install_sales_v1(op.get_bind())


def downgrade():
    uninstall_sales_v1(op.get_bind())
