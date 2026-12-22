"""Track successful generation and CSV import batches without guessing old data provenance."""
import sqlalchemy as sa

from alembic import op

revision = "fc52ea6a04d1"
down_revision = "f038a623ae14"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "dataset_origin",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.CheckConstraint("id = 1", name="singleton"),
    )


def downgrade():
    op.drop_table("dataset_origin")
