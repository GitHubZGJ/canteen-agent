"""Keep observed quantities with each backtest. Existing observations are unknown."""
import sqlalchemy as sa

from alembic import op

revision = "cc78b80e114e"
down_revision = "b9c4a7615d02"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("forecast_result", sa.Column("actual_qty", sa.Integer(), nullable=True))


def downgrade():
    with op.batch_alter_table("forecast_result") as batch:
        batch.drop_column("actual_qty")
