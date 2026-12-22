"""Bind workflow history to a dataset and identify CSV reviews without altering old facts."""
import sqlalchemy as sa

from alembic import op

revision = "42b33fce9270"
down_revision = "fc52ea6a04d1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "dataset_epoch",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.CheckConstraint("id = 1", name="singleton"),
    )
    # 历史库不一定有完整的命令行重建记录。保留旧工单和事件，不能猜测其归属。
    op.add_column("suggestion", sa.Column("dataset_generation", sa.Integer(), nullable=True))
    op.add_column("review", sa.Column("import_key", sa.String(96), nullable=True))
    op.create_index("ix_review_import_key", "review", ["import_key"], unique=True)


def downgrade():
    op.drop_index("ix_review_import_key", table_name="review")
    op.drop_column("review", "import_key")
    op.drop_column("suggestion", "dataset_generation")
    op.drop_table("dataset_epoch")
