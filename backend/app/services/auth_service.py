"""认证逻辑。单进程内按账号限制短时间内的失败及并发尝试。"""
import logging
import secrets
from collections import OrderedDict, deque
from contextlib import contextmanager
from functools import lru_cache
from threading import Lock
from time import monotonic

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ERR_BAD_CREDENTIALS, ERR_LOGIN_THROTTLED, BizException
from app.core.security import create_token, hash_password, verify_password
from app.models.user import User

logger = logging.getLogger(__name__)


class LoginAttempts:
    """每次验密先占一个名额，失败保留到窗口结束。成功与系统异常不消耗失败额度。"""
    def __init__(self, limit=8, window=60, capacity=2048, clock=monotonic):
        self.limit, self.window, self.capacity, self.clock = limit, window, capacity, clock
        self.recent = OrderedDict()
        self.lock = Lock()

    @contextmanager
    def reserve(self, username):
        with self.lock:
            now = self.clock()
            queue = self.recent.setdefault(username, deque())
            while queue and now - queue[0][0] >= self.window:
                queue.popleft()
            if len(queue) >= self.limit:
                logger.warning("登录被限流")
                raise BizException(ERR_LOGIN_THROTTLED, "登录尝试过于频繁，请稍后再试", http_status=429)
            slot = (now, object())
            queue.append(slot)
            self.recent.move_to_end(username)
            if len(self.recent) > self.capacity:
                self.recent.popitem(last=False)
        failed = False
        try:
            yield
        except BizException as exc:
            failed = exc.code == ERR_BAD_CREDENTIALS
            if failed:
                logger.info("登录凭据校验未通过")
            raise
        finally:
            if not failed:
                with self.lock:
                    if slot in queue:
                        queue.remove(slot)
                    if not queue and self.recent.get(username) is queue:
                        del self.recent[username]


attempts = LoginAttempts()


@lru_cache(maxsize=1)
def _dummy_digest():
    return hash_password(secrets.token_urlsafe(32))


def authenticate(db: Session, username: str, password: str) -> User:
    with attempts.reserve(username):
        user = db.scalar(select(User).where(User.username == username))
        # 未知账号也走同一条 bcrypt 校验路径，避免直接返回暴露账号是否存在。
        valid = verify_password(password, user.password_hash if user else _dummy_digest())
        if user is None or not valid:
            raise BizException(ERR_BAD_CREDENTIALS, "用户名或密码错误")
        return user


def login(db: Session, username: str, password: str) -> dict:
    user = authenticate(db, username, password)
    return {
        "token": create_token(user.id, user.role, user.session_version),
        "user": {"id": user.id, "username": user.username, "role": user.role},
    }
