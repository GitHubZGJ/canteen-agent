"""用户表：三级角色 admin / manager / viewer。"""
import secrets
from datetime import datetime

from sqlalchemy import DDL, BigInteger, DateTime, String, event, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class User(Base):
    __tablename__ = "user"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    # 旧库为 0，保留原登录态。新账号随机起始，避免重用已删除账号的编号时继承其会话。
    session_version: Mapped[int] = mapped_column(BigInteger, default=lambda: secrets.randbits(62) + 1,
                                                 server_default="0")
    role: Mapped[str] = mapped_column(String(16), default="viewer")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


REVOKE_SESSIONS_V1 = """CREATE TRIGGER revoke_sessions_on_password_change
AFTER UPDATE OF password_hash ON user WHEN OLD.password_hash != NEW.password_hash
BEGIN UPDATE user SET session_version = OLD.session_version + 1 WHERE id = NEW.id; END"""
event.listen(User.__table__, "after_create", DDL(REVOKE_SESSIONS_V1).execute_if(dialect="sqlite"))


class RevokedSession(Base):
    """只存已退出会话的不可用作登录凭证的摘要，令牌到期后即可清理。"""
    __tablename__ = "revoked_session"

    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)
