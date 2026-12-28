"""Persist per-session revocations across restarts and workers."""
import sqlalchemy as sa

from alembic import op

revision = "73ea6d93421a"
down_revision = "42b33fce9270"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "revoked_session",
        sa.Column("fingerprint", sa.String(64), primary_key=True),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_revoked_session_expires_at", "revoked_session", ["expires_at"])


def downgrade():
    op.drop_table("revoked_session")
