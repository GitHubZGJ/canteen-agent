"""Keep existing sessions until the account's password is changed."""
import sqlalchemy as sa

from alembic import op
from app.models.user import REVOKE_SESSIONS_V1

revision = "f038a623ae14"
down_revision = "ef491b2d0768"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("user", sa.Column("session_version", sa.BigInteger(), nullable=False, server_default="0"))
    if op.get_bind().dialect.name == "sqlite":
        op.execute(REVOKE_SESSIONS_V1)


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS revoke_sessions_on_password_change")
    op.drop_column("user", "session_version")
