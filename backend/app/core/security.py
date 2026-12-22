"""密码哈希（bcrypt）与 JWT 签发/校验。"""
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_token(user_id: int, role: str, session_version: int) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role,
        "sv": session_version,
        "iat": now,
        "exp": now + timedelta(hours=settings.jwt_expire_hours),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    """校验失败抛 jwt.PyJWTError，由调用方转换为 2001。"""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm],
                             options={"require": ["sub", "exp"]})
    except (TypeError, ValueError, OverflowError) as exc:
        raise jwt.InvalidTokenError("令牌字段格式错误") from exc
    sub = payload["sub"]
    version = payload.get("sv", 0)
    if type(payload["exp"]) is not int or type(version) is not int or not 0 <= version < 2**63:
        raise jwt.InvalidTokenError("令牌字段格式错误")
    if (not isinstance(sub, str) or not sub.isascii() or not sub.isdecimal()
            or len(sub) > 19 or not 0 < int(sub) < 2**63):
        raise jwt.InvalidTokenError("用户编号无效")
    return payload
