"""在独立数据库与有界输入上验证跨模块业务性质。"""
import asyncio
import math
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

import pandas as pd
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.agent.engine import AgentEngine
from app.analytics.optimization import DEFAULT_WEIGHTS, assign_actions, score_dishes
from app.core.config import settings as config
from app.core.database import Base
from app.core.exceptions import BizException
from app.main import app, lifespan
from app.models import (
    Dish,
    ForecastResult,
    ForecastRun,
    Order,
    User,
    WasteRecord,
)
from app.services import (
    analysis_service,
    dashboard_service,
    data_service,
    forecast_service,
)
from app.services.common import datetime_range, resolve_range
from app.tools import execute_tool
from tests.factories import catalog, sale


@settings(max_examples=16, deadline=None)
@given(day=st.dates(date(2000, 1, 1), date(2090, 1, 1)), horizon=st.integers(7, 28),
       qty=st.integers(1, 50), extra=st.integers(1, 200), dish=st.sampled_from([1, 2]))
def test_training_cutoff_and_independent_runs(day, horizon, qty, extra, dish):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        catalog(db)
        end = day + timedelta(days=27 + horizon)
        sale(db, day, qty, 1, dish)
        sale(db, end, qty, 2, dish)
        db.add_all([WasteRecord(dish_id=dish, stall_id=1, date=d, prepared_qty=500,
                               sold_qty=10, wasted_qty=20) for d in (day, end)])
        db.commit()
        def run():
            response = forecast_service.run_forecast(db, dish, horizon, 1.1)
            return forecast_service.get_run(db, response["run_id"])

        first, repeated = run(), run()
        assert first["id"] != repeated["id"]
        assert first["params"] == repeated["params"] and first["series"] == repeated["series"]
        assert db.scalar(select(func.count(ForecastResult.id))) == 6 * horizon
        db.execute(text("UPDATE order_item SET quantity=quantity+:n WHERE order_id=2"), {"n": extra})
        db.commit()
        db.execute(text("UPDATE waste_record SET wasted_qty=wasted_qty+:n WHERE date=:day"),
                   {"n": extra, "day": end.isoformat()})
        db.commit()
        updated = run()
        assert forecast_service.get_run(db, first["id"]) == first
        assert updated["params"]["prep_suggestions"] == first["params"]["prep_suggestions"]
        assert updated["mae"] != first["mae"]
        for old, new in zip(first["series"], updated["series"], strict=True):
            assert old["slot"] == new["slot"] and len(new["points"]) == horizon
            for a, b in zip(old["points"], new["points"], strict=True):
                assert {k: a[k] for k in a if k != "actual"} == {k: b[k] for k in b if k != "actual"}
                assert 0 <= b["lower"] <= b["predicted"] <= b["upper"]
    engine.dispose()


@given(role=st.sampled_from(["viewer", "", "unassigned"]), dish=st.integers(1, 99999),
       horizon=st.integers(7, 28), days=st.integers(7, 30))
def test_read_only_tools_cannot_persist(role, dish, horizon, days):
    user = User(role=role)
    for name, args in [("forecast_demand", {"dish_id": dish, "horizon": horizon}),
                       ("optimize_menu", {}), ("generate_report", {"days": days}),
                       ("create_suggestion", {"type": "other", "title": "测试", "content": {}})]:
        with pytest.raises(BizException) as err:
            execute_tool(None, user, name, args)
        assert err.value.http_status == 403


@given(role=st.sampled_from(["viewer", "manager", "admin"]), horizon=st.integers(7, 28))
def test_empty_forecast_lookup_is_read_only(role, horizon):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        result = execute_tool(db, User(role=role), "forecast_demand", {"horizon": horizon})
        assert "尚未发起过预测" in AgentEngine._compose("forecast_demand", result)
        assert db.scalar(select(func.count(ForecastRun.id))) == 0
    engine.dispose()


@given(key=st.text(alphabet="a密 \t", max_size=45))
@example(key="密" * 11)
@example(key=" " * 32)
def test_signing_key_boundary(key):
    with patch.object(config, "jwt_secret", key):
        if len(key.strip().encode("utf8")) >= 32:
            config.validate_signing_key()
        else:
            with pytest.raises(ValueError, match="JWT_SECRET"):
                config.validate_signing_key()


@settings(max_examples=14, deadline=None)
@given(flags=st.lists(st.booleans(), min_size=1, max_size=6), already_seeded=st.booleans())
def test_startup_seeds_only_empty_opted_in_database(flags, already_seeded):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    if already_seeded:
        with factory.begin() as db:
            db.add(User(username="existing", password_hash="fixture", role="manager"))
    async def boot():
        async with lifespan(app):
            pass
    with (patch("app.main.SessionLocal", factory), patch("app.main.run_migrations"),
          patch.object(config, "jwt_secret", "t" * 32), patch("app.services.seed.hash_password", return_value="fixture")):
        expected = {"existing"} if already_seeded else set()
        for flag in flags:
            with patch.object(config, "seed_demo_users", flag):
                asyncio.run(boot())
            if flag and not expected:
                expected = {"admin", "manager", "viewer"}
            with factory() as db:
                assert set(db.scalars(select(User.username))) == expected
    engine.dispose()


@settings(max_examples=30, deadline=None)
@given(prices=st.lists(st.sampled_from(["2", "NaN", "Infinity", "-inf", "0"]), min_size=1, max_size=26),
       padding=st.sampled_from(["", " ", "  "]))
def test_csv_row_conservation_and_header_normalization(prices, padding):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        catalog(db)
        header = ",".join(padding + key + padding for key in ("stall_name", "name", "price", "cost"))
        rows = [f"测试档口,新菜{i},{price},1" for i, price in enumerate(prices)]
        result = data_service.import_csv(db, "dishes", "\n".join([header, *rows]).encode())
        errors = [i for i, p in enumerate(prices, 2) if p != "2"]
        assert [e["row"] for e in result["errors"]] == errors[:20]
        assert result["total"] == result["imported"] + result["error_count"] == len(prices)
        assert result["imported"] == prices.count("2") == db.scalar(select(func.count(Dish.id))) - 2
    engine.dispose()


@settings(max_examples=40, deadline=None)
@given(values=st.lists(st.integers(0, 9), min_size=1, max_size=40), scale=st.integers(1, 1000),
       keep=st.sets(st.integers(0, 39), max_size=12), missing=st.booleans())
def test_menu_order_quota_and_weight_scale(values, scale, keep, missing):
    df = pd.DataFrame([{"dish_id": i, "stall_id": i % 2, "avg_rating": None if missing else v % 5 + 1,
                            "margin_rate": v / 10, "nutrition_score": 0.5, "waste_rate": v / 11}
                       for i, v in enumerate(values)])
    weights = {"margin": 2, "satisfaction": 1, "nutrition": 1, "waste": 1}
    first = assign_actions(score_dishes(df, weights), keep)
    second = assign_actions(score_dishes(df.iloc[::-1], {k: v * scale for k, v in weights.items()}), keep)
    assert first.equals(second)
    assert all(math.isfinite(v) and 0 <= v <= 1 for v in first["score"])
    assert set(first.loc[first.action == "汰换", "dish_id"]).isdisjoint(keep)
    for _, group in first.groupby("stall_id"):
        assert sum(group.action != "汰换") >= min(10, len(group))


@given(bad=st.sampled_from([0.0, -1.0, float("nan"), float("inf")]))
def test_invalid_weight_vectors_are_rejected(bad):
    with pytest.raises(ValueError):
        score_dishes(pd.DataFrame(), dict.fromkeys(DEFAULT_WEIGHTS, bad))


@settings(max_examples=24, deadline=None)
@given(days=st.integers(1, 60), quantities=st.lists(st.integers(1, 8), min_size=1, max_size=6))
def test_dashboard_conservation_and_date_boundaries(days, quantities):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    end = date(2026, 11, 6)
    start = end - timedelta(days=days - 1)
    with Session(engine) as db:
        catalog(db)
        for i, qty in enumerate(quantities):
            sale(db, end, qty, i, hour=(7 + 3 * i) % 24)
        db.commit()
        # 无明细的零金额订单仍占一个订单数。
        db.add(Order(order_no="empty", canteen_id=1, stall_id=1, channel="dine_in",
                     dining_time=datetime.combine(end, time(12)), amount=0))
        db.commit()
        summary = dashboard_service.summary(db, start, end)
        kpi = summary["overview"]["kpis"]
        for rows in (summary["trend"], summary["overview"]["slots"]):
            assert sum(r["revenue"] for r in rows) == kpi["revenue"]["value"] == 2 * sum(quantities)
            assert sum(r["orders"] for r in rows) == kpi["orders"]["value"] == len(quantities) + 1
        assert sum(point[2] for point in summary["heatmap"]["data"]) == len(quantities) + 1
        assert len(summary["trend"]) == days
        with pytest.raises(BizException):
            resolve_range(db, end + timedelta(days=days), None)
        assert db.scalar(select(func.count(Order.id)).where(*datetime_range(Order.dining_time, date.min, date.max))) == len(quantities) + 1
    engine.dispose()


@settings(max_examples=10, deadline=None)
@given(qty=st.integers(1, 20), calories=st.one_of(st.none(), st.integers(0, 1200)))
def test_partial_nutrition_counts_only_known_servings(qty, calories):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    day = date(2026, 11, 6)
    with Session(engine) as db:
        catalog(db)
        if calories is not None:
            db.get(Dish, 1).nutrition_json = {"calories": calories}
        sale(db, day, qty, 1)
        sale(db, day, 3, 2, dish=2)
        db.commit()
        summary = analysis_service.nutrition(db, day, day)["summary"]
        assert summary["sold_qty"] == qty + 3
        assert summary["avg_calories"] == calories
        assert summary["avg_protein_g"] is None
    engine.dispose()
