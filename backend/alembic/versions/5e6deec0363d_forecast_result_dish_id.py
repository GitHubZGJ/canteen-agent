"""forecast_result dish_id

Revision ID: 5e6deec0363d
Revises: a0257ec18a4d
Create Date: 2026-11-08 18:24:02.080443
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '5e6deec0363d'
down_revision: str | None = 'a0257ec18a4d'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('forecast_result', schema=None) as batch_op:
        batch_op.add_column(sa.Column('dish_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_forecast_result_dish_id'), ['dish_id'], unique=False)
        batch_op.create_foreign_key(
            'fk_forecast_result_dish_id_dish', 'dish', ['dish_id'], ['id']
        )
    # 旧版全菜单运行没有逐行菜品标识，只能可靠回填单菜品运行。
    op.execute(sa.text(
        "UPDATE forecast_result SET dish_id = "
        "(SELECT dish_id FROM forecast_run WHERE forecast_run.id = forecast_result.run_id)"
    ))


def downgrade() -> None:
    with op.batch_alter_table('forecast_result', schema=None) as batch_op:
        batch_op.drop_constraint('fk_forecast_result_dish_id_dish', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_forecast_result_dish_id'))
        batch_op.drop_column('dish_id')
