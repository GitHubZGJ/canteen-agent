"""销售事实查询。SQLite 读事务内的按日汇总，其余方言按相同口径查询明细。"""
from datetime import date

from sqlalchemy import (
    Integer,
    String,
    case,
    column,
    distinct,
    extract,
    func,
    select,
    table,
)
from sqlalchemy.orm import Session

from app.analytics.metrics import MEAL_HOURS
from app.core.sales_rollup import DAILY, HOURLY
from app.models import Order, OrderItem
from app.services.common import datetime_range

_daily = table(DAILY, column("day", String), column("stall_id", Integer), column("dish_id", Integer),
               column("slot", String), column("quantity", Integer), column("cents", Integer))
_hourly = table(HOURLY, column("day", String), column("hour", Integer),
                column("orders", Integer), column("cents", Integer))


def sales(db: Session, start: date, end: date):
    """供看板、菜品、排名及回测共用。只在输出金额时从分转元。"""
    if db.get_bind().dialect.name == "sqlite":
        stmt = select(_daily).where(_daily.c.day.between(str(start), str(end)))
    else:
        hour = extract("hour", Order.dining_time)
        slot = case(*[(hour.between(lo, hi - 1), name) for name, (lo, hi) in MEAL_HOURS.items()],
                    else_="other")
        stmt = (select(func.date(Order.dining_time).label("day"), Order.stall_id, OrderItem.dish_id,
                       slot.label("slot"), OrderItem.quantity, (OrderItem.amount * 100).label("cents"))
                .join(Order, Order.id == OrderItem.order_id).where(*datetime_range(Order.dining_time, start, end)))
    return stmt.subquery("sales")


def hourly(db: Session, start: date, end: date):
    if db.get_bind().dialect.name == "sqlite":
        return select(_hourly).where(_hourly.c.day.between(str(start), str(end))).order_by(
            _hourly.c.day, _hourly.c.hour)
    day, hour = func.date(Order.dining_time), extract("hour", Order.dining_time)
    return (select(day, hour, func.count(distinct(Order.id)), func.coalesce(func.sum(OrderItem.amount), 0) * 100)
            .select_from(Order).outerjoin(OrderItem, Order.id == OrderItem.order_id)
            .where(*datetime_range(Order.dining_time, start, end))
            .group_by(day, hour).order_by(day, hour))
