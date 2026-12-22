"""经营数据的两种边界。整库重建切换代次，任一经营事实变化都会更新分析版本。"""
import sqlite3
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.database import begin_sqlite_write
from app.core.exceptions import ERR_PARAM, BizException
from app.models import DatasetEpoch


def generation(db: Session) -> int:
    return db.scalar(select(DatasetEpoch.generation).where(DatasetEpoch.id == 1)) or 0


def advance_generation(db: Session) -> None:
    """调用方已经取得写锁，换代和清空经营表由同一事务提交或回滚。"""
    db.merge(DatasetEpoch(id=1, generation=generation(db) + 1))
    db.flush()


def lock_for_write(db: Session) -> None:
    try:
        begin_sqlite_write(db.connection())
    except OperationalError as exc:
        code = getattr(exc.orig, "sqlite_errorcode", 0)
        if (code & 255) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise
        raise BizException(ERR_PARAM, "经营数据正在更新，请稍后重试", http_status=409) from exc


def require_current(saved: int | None, active: int) -> None:
    if saved != active:
        raise BizException(ERR_PARAM, "记录属于旧数据集或来源未确认，仅供查阅。请用当前数据重新创建。",
                           http_status=409)


@dataclass(frozen=True)
class SourceVersion:
    generation: int
    revision: bytes | None

    @classmethod
    def read(cls, db: Session):
        """在取得分析输入的同一快照内捕获版本，避免先计算、后取版本。"""
        conn = db.connection()
        token = conn.exec_driver_sql("SELECT token FROM analytics_revision WHERE id=1").scalar_one() \
            if conn.dialect.name == "sqlite" else None
        return cls(generation(db), token)

    def lock_and_verify(self, db: Session) -> None:
        # 先抢占 SQLite 写事务再复核，直至结果和操作日志一同提交，不能留下第二个竞态窗口。
        lock_for_write(db)
        if self != self.read(db):
            raise BizException(ERR_PARAM, "计算期间经营数据已变化，本次结果未保存，请刷新后重试。",
                               http_status=409)
