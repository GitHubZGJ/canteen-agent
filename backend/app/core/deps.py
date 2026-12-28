"""鉴权依赖：当前用户与角色校验（对应既定 @RequireRole 写法）。"""
import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import ERR_FORBIDDEN, ERR_UNAUTHORIZED, BizException
from app.core.security import SessionProof, decode_token, session_fingerprint
from app.core.web_session import COOKIE, browser_request
from app.models.user import User
from app.services.auth_service import active_user

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    browser = browser_request(request)
    if len(request.headers.getlist("authorization")) > 1:
        raise BizException(ERR_UNAUTHORIZED, "鉴权头重复", 401)
    token = request.cookies.get(COOKIE) if browser else (credentials.credentials if credentials else None)
    if not token:
        raise BizException(ERR_UNAUTHORIZED, "未登录或缺少 token", http_status=401)
    invalid = BizException(ERR_UNAUTHORIZED, "token 无效或已过期", http_status=401)
    try:
        payload = decode_token(token)
    except jwt.PyJWTError:
        raise invalid from None
    proof = SessionProof(session_fingerprint(token), payload["exp"], browser)
    # 只有身份恢复请求可以没有会话标识。旧标签页不得自动拿新账户的 Cookie 操作。
    restoring = request.method == "GET" and request.url.path == "/api/auth/me"
    if browser and not restoring and request.headers.getlist("x-canteen-context") != [proof.fingerprint]:
        raise invalid
    user = active_user(db, int(payload["sub"]), proof)
    if (user is None or user.session_version != payload.get("sv", 0)
            or user.role != payload["role"]):
        raise invalid
    request.state.session_proof = proof
    return user


def require_role(*roles: str):
    """角色依赖工厂：require_role("admin", "manager")。"""

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise BizException(ERR_FORBIDDEN, "权限不足", http_status=403)
        return user

    return checker


require_manager = require_role("admin", "manager")
