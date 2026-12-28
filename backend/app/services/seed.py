"""默认用户播种：仅在 user 表为空时创建，幂等。

演示账号见 README；生产部署后应立即改密。
"""
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password, verify_password
from app.models.user import User

DEFAULT_USERS = [
    ("admin", "Admin@123", "admin"),
    ("manager", "Manager@123", "manager"),
    ("viewer", "Viewer@123", "viewer"),
]


@lru_cache(maxsize=32)
def _matches_demo_password(username: str, digest: str) -> bool:
    # 仅检查预定义账号。改密后摘要变化，缓存不会让旧判断继续生效。
    return any(name == username and verify_password(password, digest)
               for name, password, _ in DEFAULT_USERS)


def account_enabled(user: User) -> bool:
    return user.role in ("admin", "manager", "viewer") and (
        settings.seed_demo_users or not _matches_demo_password(user.username, user.password_hash)
    )


def seed_default_users(db: Session) -> int:
    if db.scalar(select(User).limit(1)) is not None:
        return 0
    for username, password, role in DEFAULT_USERS:
        db.add(User(username=username, password_hash=hash_password(password), role=role))
    db.commit()
    return len(DEFAULT_USERS)
