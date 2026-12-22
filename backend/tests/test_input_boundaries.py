"""在隔离数据库验证边界输入、错误协议和写入后的状态。"""
import csv
import json
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import jwt
import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.business_time import audit_time
from app.core.config import Settings
from app.core.config import settings as config
from app.core.database import Base
from app.core.exceptions import BizException
from app.models import (
    DatasetOrigin,
    Dish,
    OperationLog,
    Order,
    OrderItem,
    Review,
    Stall,
    Suggestion,
)
from app.services import (
    analysis_service,
    dashboard_service,
    data_service,
    dish_service,
    report_service,
)
from scripts.verification import login_headers
from tests.factories import catalog


@settings(max_examples=24)
@given(ts=st.datetimes(datetime(2000, 1, 1), datetime(2099, 12, 31)),
       zone=st.sampled_from(["UTC", "Asia/Shanghai", "America/New_York"]))
def test_audit_clock_uses_configured_business_timezone(ts, zone):
    utc = ts.replace(tzinfo=UTC)
    expected = utc.astimezone(ZoneInfo(zone)).replace(tzinfo=None)
    with patch.object(config, "business_timezone", zone):
        for value in (ts, utc, utc.astimezone(ZoneInfo("Asia/Shanghai"))):
            assert datetime.fromisoformat(audit_time(value)) == expected


@given(suffix=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=20))
@example(suffix="Clock")
def test_invalid_timezone_fails_early(suffix):
    with pytest.raises(ValueError, match="BUSINESS_TIMEZONE"):
        Settings(_env_file=None, business_timezone=f"Invalid/{suffix}")


@pytest.mark.parametrize("body", [
    {"sub": "1"}, {"sub": "oops", "exp": 2_000_000_000},
    {"sub": "9" * 24, "exp": 2_000_000_000}, {"exp": 2_000_000_000},
    {"sub": "1", "exp": (datetime.now(UTC) - timedelta(days=1)).timestamp()},
])
def test_unusable_token_claims_are_unauthorized(client, body):
    token = jwt.encode(body, config.jwt_secret, algorithm=config.jwt_algorithm)
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json() == {"code": 2001, "msg": "token 无效或已过期", "data": None}


@settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(small=st.integers(1, 2**63 - 1), large=st.integers(2**63, 2**100))
@example(small=1, large=2**64)
def test_invalid_association_has_no_side_effect(client_factory, small, large):
    client, engine = client_factory()
    client.headers.update(login_headers(client))
    for reference in (small, large):
        response = client.post("/api/suggestions", json={"title": "无效关联", "run_id": reference})
        assert response.status_code == 400
        assert response.json()["code"] == 1001 and "run_id" in response.json()["msg"]
    with Session(engine) as db:
        assert db.scalar(select(func.count(Suggestion.id))) == 0
        assert db.scalar(select(func.count(OperationLog.id))) == 0


@settings(max_examples=16, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(report_days=st.integers(2, 30), data_days=st.integers(30, 365), offset=st.integers(0, 364))
@example(report_days=7, data_days=30, offset=0)
def test_dates_outside_a_computable_window_are_rejected(client_with_data, report_days, data_days, offset):
    # 只发无法构造起始日的请求。已播种数据的模板使意外重建或误生成周报可观察。
    client, engine = client_with_data

    def early_day(days, index):
        return date.fromordinal(1 + index % (days - 1)).isoformat()

    with Session(engine) as db:
        original = db.get(DatasetOrigin, 1).details
    for endpoint, payload in [
        ("/api/reports/weekly", {"end": early_day(report_days, offset), "days": report_days}),
        ("/api/data/generate", {"end_date": early_day(data_days, offset + 1), "days": data_days, "reset": True}),
    ]:
        response = client.post(endpoint, json=payload)
        assert response.status_code == 400
        assert response.json()["code"] == 1001 and "日期" in response.json()["msg"]
    with Session(engine) as db:
        assert db.get(DatasetOrigin, 1).details == original
        assert not db.scalar(select(OperationLog.id))
    assert client.get("/api/reports").json()["data"] == []


@settings(max_examples=15, deadline=None)
@given(value=st.sampled_from(["1.001", "1e+309", "1e9999999", "100000000", "0.002", "0.999", "9_999.9"]),
       nutrition=st.sampled_from(["-1", "NaN", "Infinity", "-0.01", "1e308"]))
def test_invalid_amounts_and_nutrition_leave_valid_rows_intact(value, nutrition):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        catalog(db)
        raw = ("stall_name,name,price,cost,calories\n"
               f"测试档口,坏金额,{value},0,200\n测试档口,坏营养,8,5,{nutrition}\n"
               "测试档口,正常菜,8.99,4.20,0\n")
        result = data_service.import_csv(db, "dishes", raw.encode())
        assert [row["row"] for row in result["errors"]] == [2, 3]
        assert result["imported"] == 1
        assert db.scalar(select(func.count(Dish.id))) == 3
    engine.dispose()


@settings(max_examples=8, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(depth=st.integers(0, 7))
@example(depth=0)
def test_nonfinite_nested_content_cannot_persist_or_poison_history(client_factory, depth):
    client, engine = client_factory()
    client.headers.update(login_headers(client))
    for value in ("1e999", "-1e999", "NaN", "Infinity"):
        value = "[" * depth + value + "]" * depth
        response = client.post("/api/suggestions", headers={"Content-Type": "application/json"},
                               content='{"title":"异常数据","content":{"rows":[{"price":' + value + '}]}}')
        assert response.status_code == 400 and response.json()["code"] == 1001
    with Session(engine) as db:
        assert db.scalar(select(func.count(Suggestion.id))) == 0
        assert db.scalar(select(func.count(OperationLog.id))) == 0
    assert client.get("/api/suggestions").json()["data"]["total"] == 0
    with Session(engine) as db:
        db.add(Suggestion(title="旧数据", type="other", created_by=1, content_json={"qty": float("inf")}))
        db.commit()
    result = client.get("/api/suggestions").json()["data"]
    assert result["total"] == 1 and "历史工单" in result["items"][0]["content"]["note"]
    with Session(engine) as db:
        assert db.scalar(select(Suggestion.content_json))["qty"] == float("inf")


@settings(max_examples=6, deadline=None)
@given(day=st.sampled_from([date.min, date(2026, 11, 6), date.max]), has_menu=st.booleans())
def test_empty_ranges_are_serializable_and_balanced(day, has_menu):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        if has_menu:
            catalog(db)
            db.commit()
        analyses = [fn(db, day, day) for fn in (analysis_service.portfolio, analysis_service.reviews,
                                               analysis_service.waste, analysis_service.nutrition)]
        summary = dashboard_service.summary(db, day, day)
        dishes = dish_service.list_dishes(db, 1, 20, None, None, "无匹配", day, day)
        weekly = report_service.generate_weekly(db, day, 1)
        json.dumps([analyses, summary, dishes, weekly], allow_nan=False)
        assert len(analyses[0]["dishes"]) == (2 if has_menu else 0)
        assert summary["overview"]["kpis"]["orders"]["value"] == dishes["total"] == 0
        assert summary["trend"][0]["revenue"] == 0 and summary["ranking"] == []
        assert "| 营收 | ¥0.0 |" in weekly["content_md"]
    engine.dispose()


@settings(max_examples=12, deadline=None)
@given(quantity=st.integers(min_value=50_000_000, max_value=2**100))
def test_overflowing_order_does_not_lose_valid_neighbor(quantity):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        catalog(db)
        raw = ("order_no,stall_name,dish_name,quantity,dining_time\n"
               f"坏单,测试档口,菜品1,{quantity},2026-11-01\n"
               "好单,测试档口,菜品2,2,2026-11-01\n")
        result = data_service.import_csv(db, "orders", raw.encode())
        assert result["imported"] == 1 and result["errors"][0]["row"] == 2
        assert db.scalars(select(Order.order_no)).all() == ["好单"]
        assert db.scalars(select(OrderItem.quantity)).all() == [2]
    engine.dispose()


@settings(max_examples=18, deadline=None)
@given(lines=st.integers(0, 20), oversize=st.booleans(), extra=st.integers(1, 120),
       newline=st.sampled_from(["\n", "\r\n", "\r"]))
@example(lines=0, oversize=False, extra=1, newline="\n")
@example(lines=0, oversize=True, extra=1, newline="\n")
def test_malformed_csv_is_a_controlled_error(lines, oversize, extra, newline):
    broken = "x" * (csv.field_size_limit() + extra) if oversize else '"' + "未闭合" * extra
    payload = newline.join(["stall_name,name,price,cost", *(["档口,菜,8,4"] * lines), broken])
    with pytest.raises(BizException) as err:
        data_service.import_csv(None, "dishes", payload.encode())
    assert err.value.code == 1001 and f"CSV 第 {lines + 2} 行" in err.value.msg


@settings(max_examples=10, deadline=None)
@given(duplicates=st.integers(1, 5), ambiguous_stall=st.booleans())
@example(duplicates=1, ambiguous_stall=True)
def test_duplicate_names_cannot_silently_route_to_last_row(duplicates, ambiguous_stall):
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            catalog(db)
            files = {
                "orders": "order_no,stall_name,dish_name,quantity,dining_time\n1,测试档口,菜品1,1,2026-11-06",
                "reviews": "stall_name,dish_name,rating\n测试档口,菜品1,5",
            }
            for _ in range(duplicates):
                if ambiguous_stall:
                    db.add(Stall(canteen_id=1, name="测试档口", category="测试"))
                    files["dishes"] = "stall_name,name,price,cost\n测试档口,新菜,8,4"
                else:
                    db.add(Dish(stall_id=1, name="菜品1", category="测试", price=5, cost=2))
            db.commit()
            for kind, payload in files.items():
                result = data_service.import_csv(db, kind, payload.encode())
                assert result["imported"] == 0 and result["error_count"] == 1
                assert result["errors"][0]["row"] == 2
                assert ("档口重名" if ambiguous_stall else "菜品重名") in result["errors"][0]["msg"]
            assert db.scalar(select(func.count(Dish.id))) == 2 + (0 if ambiguous_stall else duplicates)
            for model in (Order, Review, DatasetOrigin):
                assert not db.scalar(select(model.id))
    finally:
        engine.dispose()
