"""查询共用：日期区间解析（默认锚定数据最大日期）与方言中立的时间过滤。"""
import json
from datetime import date, datetime, time, timedelta

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.metrics import MEAL_HOURS
from app.core.exceptions import ERR_PARAM, BizException
from app.models import OperationLog, Order

DEFAULT_WINDOW_DAYS = 30
MAX_WINDOW_DAYS = 3660


def log_operation(db: Session, user_id: int, action: str, target: str, detail: str = "") -> None:
    """加入业务所在的事务，不单独提交，也不记录凭据和聊天正文。"""
    db.add(OperationLog(user_id=user_id, action=action, target=target, detail=detail))


def window_start(end: date, days: int) -> date:
    if not 1 <= days <= end.toordinal():
        raise BizException(ERR_PARAM, "日期区间超出支持范围")
    return end - timedelta(days=days - 1)


def check_span(start: date, end: date) -> None:
    if start > end:
        raise BizException(ERR_PARAM, "开始日期不能晚于结束日期")
    if (end - start).days >= MAX_WINDOW_DAYS:
        raise BizException(ERR_PARAM, f"日期跨度不能超过 {MAX_WINDOW_DAYS} 天，请缩小查询区间")


def df_records(df: pd.DataFrame) -> list[dict]:
    """DataFrame → JSON 安全的字典列表（numpy 类型与 NaN 统一处理）。"""
    return json.loads(df.to_json(orient="records", date_format="iso"))


def resolve_range(db: Session, start: date | None, end: date | None) -> tuple[date, date]:
    end = end or data_max_date(db)
    if start is None:
        start = date.fromordinal(max(1, end.toordinal() - DEFAULT_WINDOW_DAYS + 1))
    check_span(start, end)
    return start, end


def datetime_range(column, start: date, end: date) -> tuple:
    """左闭右开区间，避免各数据库 date() 方言差异。"""
    lo = datetime.combine(start, time.min)
    if end == date.max:
        return column >= lo, column <= datetime.max
    hi = datetime.combine(end + timedelta(days=1), time.min)
    return (column >= lo, column < hi)


def slot_of_hour(hour: int) -> str:
    """就餐时段口径：早 7～10、午 11～14、晚 17～20，其余归其他。"""
    for slot, (start, end) in MEAL_HOURS.items():
        if start <= hour < end:
            return slot
    return "other"


def data_max_date(db: Session) -> date:
    m = db.scalar(select(func.max(Order.dining_time)))
    if m is None:
        raise BizException(ERR_PARAM, "暂无经营数据，请先生成或导入数据")
    return m.date()
