"""看板服务：KPI、趋势、排行、时段热力。"""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.analytics.metrics import compute_kpis, with_delta
from app.core.analytics_cache import cached_analysis, consistent_read
from app.models import Dish, Review, Stall, WasteRecord
from app.services.common import datetime_range, resolve_range, slot_of_hour
from app.services.sales import hourly, sales

SLOT_ORDER = [("breakfast", "早餐"), ("lunch", "午餐"), ("dinner", "晚餐"), ("other", "其他")]
WEEKDAY_LABELS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _kpi_sums(db: Session, start: date, end: date) -> dict:
    facts = sales(db, start, end)
    cents, cost_total = db.execute(
        select(func.coalesce(func.sum(facts.c.cents), 0),
               func.coalesce(func.sum(facts.c.quantity * Dish.cost), 0.0))
        .join(Dish, facts.c.dish_id == Dish.id)
    ).one()
    order_count = sum(row[2] for row in _hourly_sales(db, start, end))
    prepared, wasted = db.execute(
        select(func.coalesce(func.sum(WasteRecord.prepared_qty), 0),
               func.coalesce(func.sum(WasteRecord.wasted_qty), 0))
        .where(WasteRecord.date >= start, WasteRecord.date <= end)
    ).one()
    rlo, rhi = datetime_range(Review.created_at, start, end)
    rating_sum, rating_count = db.execute(
        select(func.coalesce(func.sum(Review.rating), 0.0), func.count(Review.id))
        .where(rlo, rhi)
    ).one()
    return {
        "revenue": float(cents) / 100, "order_count": int(order_count),
        "cost_total": float(cost_total), "prepared": int(prepared), "wasted": int(wasted),
        "rating_sum": float(rating_sum), "rating_count": int(rating_count),
    }


def kpi_range(db: Session, start: date, end: date) -> dict:
    """指定区间的 KPI 口径值，供效果归因等领域模块复用。"""
    return compute_kpis(**_kpi_sums(db, start, end))


@cached_analysis
def _hourly_sales(db: Session, start: date, end: date) -> list:
    return [[str(d), int(h), n, int(cents)] for d, h, n, cents in db.execute(hourly(db, start, end))]


@cached_analysis
def overview(db: Session, start: date | None, end: date | None) -> dict:
    start, end = resolve_range(db, start, end)
    days = (end - start).days + 1
    current = kpi_range(db, start, end)
    previous_end = start.toordinal() - 1
    previous = (kpi_range(db, date.fromordinal(max(1, start.toordinal() - days)), date.fromordinal(previous_end))
                if previous_end else compute_kpis(0, 0, 0, 0, 0, 0, 0))
    groups = defaultdict(lambda: [0, 0])
    for _, hour, orders, cents in _hourly_sales(db, start, end):
        group = groups[slot_of_hour(hour)]
        group[0] += orders
        group[1] += cents
    slots = [{"slot": key, "label": label, "orders": groups[key][0], "revenue": groups[key][1] / 100}
             for key, label in SLOT_ORDER]
    return {"range": {"start": str(start), "end": str(end)},
            "kpis": with_delta(current, previous), "slots": slots}


@consistent_read
def trend(db: Session, start: date | None, end: date | None) -> dict:
    start, end = resolve_range(db, start, end)
    groups = defaultdict(lambda: [0, 0])
    for day, _, orders, cents in _hourly_sales(db, start, end):
        groups[day][0] += orders
        groups[day][1] += cents
    items = []
    for offset in range((end - start).days + 1):
        day = (start + timedelta(days=offset)).isoformat()
        orders, cents = groups[day]
        items.append({"date": day, "orders": orders, "revenue": cents / 100,
                      "avg_value": round((cents / 100) / orders, 2) if orders else 0.0})
    return {"range": {"start": str(start), "end": str(end)}, "items": items}


@cached_analysis
def ranking(db: Session, start: date | None, end: date | None,
            scope: str = "stall", limit: int = 10) -> dict:
    start, end = resolve_range(db, start, end)
    facts = sales(db, start, end)
    entity = Stall if scope == "stall" else Dish
    entity_id = facts.c.stall_id if scope == "stall" else facts.c.dish_id
    stmt = (
        select(entity.id, entity.name,
               func.sum(facts.c.cents).label("revenue"),
               func.sum(facts.c.quantity).label("quantity"))
        .select_from(facts).join(entity, entity_id == entity.id)
        .group_by(entity.id, entity.name)
        .order_by(desc("revenue"), entity.id)
        .limit(limit)
    )
    rows = db.execute(stmt).all()
    return {"range": {"start": str(start), "end": str(end)}, "scope": scope,
            "items": [{"id": r.id, "name": r.name, "revenue": round(float(r.revenue) / 100, 2),
                       "quantity": int(r.quantity)} for r in rows]}


@consistent_read
def heatmap(db: Session, start: date | None, end: date | None) -> dict:
    start, end = resolve_range(db, start, end)
    counts = defaultdict(int)
    for day, hour, orders, _ in _hourly_sales(db, start, end):
        counts[(date.fromisoformat(day).weekday(), hour)] += orders
    hours = sorted({h for _, h in counts}) if counts else list(range(7, 20))
    positions = {h: i for i, h in enumerate(hours)}
    return {"range": {"start": str(start), "end": str(end)}, "days": WEEKDAY_LABELS,
            "hours": hours, "data": [[positions[h], w, counts[w, h]] for w, h in sorted(counts)]}


@cached_analysis
def summary(db: Session, start: date | None, end: date | None) -> dict:
    start, end = resolve_range(db, start, end)
    return {"overview": overview(db, start, end), "trend": trend(db, start, end)["items"],
            "ranking": ranking(db, start, end, "stall", 8)["items"], "heatmap": heatmap(db, start, end)}
