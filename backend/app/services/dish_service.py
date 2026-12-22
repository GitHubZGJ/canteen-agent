"""菜品服务：列表（分页筛选）与单品分析。"""
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.reviews import summarize_reviews
from app.core.analytics_cache import cached_analysis
from app.core.exceptions import BizException
from app.models import Dish, Stall, WasteRecord
from app.services.common import df_records, resolve_range
from app.services.frames import dish_stats_frame, reviews_frame
from app.services.sales import sales


@cached_analysis
def list_dishes(db: Session, page: int, page_size: int, stall_id: int | None,
                category: str | None, keyword: str | None,
                start: date | None, end: date | None) -> dict:
    start, end = resolve_range(db, start, end)
    df = dish_stats_frame(db, start, end)
    if stall_id is not None:
        df = df[df["stall_id"] == stall_id]
    if category:
        df = df[df["category"] == category]
    if keyword:
        df = df[df["name"].str.contains(keyword, regex=False)]
    df = df.sort_values(["revenue", "dish_id"], ascending=[False, True])
    total = len(df)
    page_df = df.iloc[(page - 1) * page_size: page * page_size]
    return {"range": {"start": str(start), "end": str(end)},
            "total": total, "items": df_records(page_df)}


@cached_analysis
def dish_analysis(db: Session, dish_id: int, start: date | None, end: date | None) -> dict:
    start, end = resolve_range(db, start, end)
    dish = db.get(Dish, dish_id, populate_existing=True)
    if dish is None:
        raise BizException(1002, "菜品不存在", http_status=404)
    stall = db.get(Stall, dish.stall_id, populate_existing=True)
    f = sales(db, start, end).c
    stmt = (select(f.day, func.sum(f.quantity), func.sum(f.cents))
            .where(f.dish_id == dish_id).group_by(f.day))
    daily = {str(day): (int(qty), int(cents)) for day, qty, cents in db.execute(stmt)}
    trend = []
    for offset in range((end - start).days + 1):
        day = str(start + timedelta(days=offset))
        quantity, cents = daily.get(day, (0, 0))
        trend.append({"date": day, "quantity": quantity, "revenue": cents / 100})

    reviews = reviews_frame(db, start, end, dish_id)
    recent = reviews.sort_values("created_at", ascending=False).head(5)
    prepared, wasted = db.execute(
        select(func.coalesce(func.sum(WasteRecord.prepared_qty), 0),
               func.coalesce(func.sum(WasteRecord.wasted_qty), 0))
        .where(WasteRecord.dish_id == dish_id, WasteRecord.date.between(start, end))
    ).one()

    return {
        "range": {"start": str(start), "end": str(end)},
        "dish": {"id": dish.id, "name": dish.name, "category": dish.category,
                 "price": float(dish.price), "stall_name": stall.name if stall else ""},
        "trend": trend,
        "reviews": {"summary": summarize_reviews(reviews),
                    "recent": df_records(recent[["rating", "content", "created_at"]])},
        "waste": {"prepared": prepared, "wasted": wasted,
                  "rate": round(wasted / prepared, 4) if prepared else 0.0},
    }
