"""认证逻辑。单进程内按账号限制短时间内的失败及并发尝试。"""
import logging
import secrets
from collections import OrderedDict, deque
from contextlib import contextmanager
from functools import lru_cache
from threading import Lock
from time import monotonic, time

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from app.core.database import begin_sqlite_write
from app.core.exceptions import ERR_BAD_CREDENTIALS, ERR_LOGIN_THROTTLED, BizException
from app.core.security import SessionProof, create_token, hash_password, verify_password
from app.models.user import RevokedSession, User
from app.services.seed import account_enabled

logger = logging.getLogger(__name__)


class LoginAttempts:
    """每次验密先占一个名额，失败保留到窗口结束。成功与系统异常不消耗失败额度。"""
    def __init__(self, limit=8, window=60, capacity=2048, clock=monotonic):
        self.limit, self.window, self.capacity, self.clock = limit, window, capacity, clock
        self.recent = OrderedDict()
        self.lock = Lock()
        self.pending = set()

    def _expired(self, slot, now):
        return slot not in self.pending and now - slot[0] >= self.window

    @contextmanager
    def reserve(self, username):
        with self.lock:
            now = self.clock()
            if username not in self.recent and len(self.recent) >= self.capacity:
                # 容量压力不能清空另一个账号仍有效的配额。仅回收已过期或空的队列。
                expired = [key for key, slots in self.recent.items()
                           if all(self._expired(slot, now) for slot in slots)]
                for key in expired:
                    del self.recent[key]
                if len(self.recent) >= self.capacity:
                    raise BizException(ERR_LOGIN_THROTTLED, "登录尝试过于频繁，请稍后再试", http_status=429)
            queue = self.recent.setdefault(username, deque())
            for old in tuple(queue):
                if self._expired(old, now):
                    queue.remove(old)
            if len(queue) >= self.limit:
                logger.warning("登录被限流")
                raise BizException(ERR_LOGIN_THROTTLED, "登录尝试过于频繁，请稍后再试", http_status=429)
            slot = (now, object())
            self.pending.add(slot)
            queue.append(slot)
            self.recent.move_to_end(username)
        failed = False
        try:
            yield
        except BizException as exc:
            failed = exc.code == ERR_BAD_CREDENTIALS
            if failed:
                logger.info("登录凭据校验未通过")
            raise
        finally:
            with self.lock:
                self.pending.remove(slot)
                if not failed:
                    queue.remove(slot)
                    if not queue:
                        del self.recent[username]


attempts = LoginAttempts()


@lru_cache(maxsize=1)
def _dummy_digest():
    return hash_password(secrets.token_urlsafe(32))


def authenticate(db: Session, username: str, password: str) -> User:
    user = db.scalar(select(User).where(User.username == username))
    # 未知用户名共享有限的配额分组，不允许随意填满账号限流表。
    bucket = username if user is not None else hash(username) % 128
    with attempts.reserve(bucket):
        # 未知账号也走同一条 bcrypt 校验路径，避免直接返回暴露账号是否存在。
        valid = verify_password(password, user.password_hash if user else _dummy_digest())
        if user is None or not valid or not account_enabled(user):
            raise BizException(ERR_BAD_CREDENTIALS, "用户名或密码错误")
        return user


def login(db: Session, username: str, password: str) -> dict:
    user = authenticate(db, username, password)
    return {
        "token": create_token(user.id, user.role, user.session_version),
        "user": {"id": user.id, "username": user.username, "role": user.role},
    }


def active_user(db: Session, user_id: int, proof: SessionProof | None) -> User | None:
    stmt = select(User).where(User.id == user_id).execution_options(populate_existing=True)
    if proof is not None:
        if proof.expires_at <= time():
            return None
        stmt = stmt.where(~exists().where(RevokedSession.fingerprint == proof.fingerprint))
    user = db.scalar(stmt)
    return user if user is not None and account_enabled(user) else None


def logout(db: Session, proof: SessionProof) -> None:
    begin_sqlite_write(db.connection())
    now = int(time())
    db.execute(delete(RevokedSession).where(RevokedSession.expires_at <= now))
    if proof.expires_at > now:
        db.merge(RevokedSession(fingerprint=proof.fingerprint, expires_at=proof.expires_at))
    db.commit()
