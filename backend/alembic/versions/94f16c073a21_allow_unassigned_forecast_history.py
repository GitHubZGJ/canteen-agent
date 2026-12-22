"""允许保存缺少菜品归属的旧版预测点。"""
import sqlalchemy as sa

from alembic import op

revision = "94f16c073a21"
down_revision = "5e6deec0363d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 已经通过原版 5e6 迁移的安装仍是 NOT NULL；新安装已允许 NULL。
    columns = sa.inspect(op.get_bind()).get_columns("forecast_result")
    if any(c["name"] == "dish_id" and not c["nullable"] for c in columns):
        with op.batch_alter_table("forecast_result") as batch:
            batch.alter_column("dish_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    # 仓库中修正后的 5e6 同样支持无归属的历史记录。
    pass
