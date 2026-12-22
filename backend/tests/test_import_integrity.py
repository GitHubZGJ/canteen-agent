"""真实 CSV 工作流。重试只补新增评价，异常日期隔离，可核对的订单时间更正。"""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from app.core.exceptions import BizException
from app.models import OperationLog, Order, Review, User
from app.services import data_service as data
from app.services.dashboard_service import overview
from app.services.dataset import advance_generation
from app.services.forecast_service import get_run, run_forecast
from scripts.verification import login_headers
from tests.factories import catalog, database, sale
from tests.test_data_api import upload

REVIEWS = "stall_name,dish_name,rating,content,created_at,review_id\n"
ORDERS = "order_no,stall_name,dish_name,quantity,dining_time\n"
DAY = date(2025, 2, 25)


@contextmanager
def working_db():
    with TemporaryDirectory() as tmp:
        engine = database(Path(tmp) / "csv.db")
        try:
            with Session(engine, expire_on_commit=False) as db:
                user = User(username="local", role="manager", password_hash="unused")
                db.add(user)
                catalog(db)
                sale(db, DAY, 2, 1)
                db.commit()
                yield db, user
        finally:
            engine.dispose()


@settings(max_examples=18, deadline=None)
@given(rating=st.integers(1, 5), copies=st.integers(1, 7), retry=st.integers(1, 4),
       with_id=st.booleans(), with_time=st.booleans())
@example(rating=1, copies=1, retry=2, with_id=False, with_time=True)
def test_partial_review_retry_never_recounts_already_saved_rows(rating, copies, retry, with_id, with_time):
    stamp = str(DAY) if with_time else ""
    valid = [f"测试档口,菜品1,5,很好,{stamp},{i if with_id else ''}\n" for i in range(copies)]
    bad = f"测试档口,菜品1,0,另一条,{stamp},{'new' if with_id else ''}\n"
    fixed = bad.replace(",0,另一条", f",{rating},另一条")
    with working_db() as (db, user):
        for n in range(retry + 1):
            raw = REVIEWS + ("".join(valid) + bad if n == 0 else fixed + "".join(valid[::-1]))
            time = datetime.combine(DAY, datetime.min.time()) + timedelta(hours=n)
            with patch.object(data, "business_now", return_value=time):
                result = data.import_csv(db, "reviews", raw.encode(), user=user)
            assert result["total"] == copies + 1
            assert result["imported"] == (copies if n == 0 else 1 if n == 1 else 0)
            assert result["error_count"] == result["total"] - result["imported"]
        assert db.scalar(select(func.count(Review.id))) == copies + 1
        assert db.scalar(select(func.count(func.distinct(Review.import_key)))) == copies + 1
        assert overview(db, DAY, DAY)["kpis"]["satisfaction"]["value"] == round((5 * copies + rating) / (copies + 1), 2)


@settings(max_examples=9, deadline=None)
@given(count=st.integers(2, 10), changed=st.integers(1, 4))
def test_equal_feedback_from_distinct_people_and_conflicting_ids(count, changed):
    with working_db() as (db, user):
        for i in range(count):
            row = f"测试档口,菜品1,5,很好,2025-02-25,ID-{i}\n"
            raw = REVIEWS + row + row.replace(",5,", f",{changed},")
            result = data.import_csv(db, "reviews", raw.encode(), user=user)
            assert result["imported"] == 1 and result["errors"][0]["row"] == 3
        assert db.scalars(select(Review.rating)).all() == [5] * count


@settings(max_examples=10, deadline=None)
@given(ahead=st.integers(1, 12000), valid_first=st.booleans())
@example(ahead=3652, valid_first=False)
def test_future_order_is_rejected_without_advancing_anchor_or_consuming_number(ahead, valid_first):
    with working_db() as (db, user):
        for i in range(1, 56):
            sale(db, DAY - timedelta(days=i), 1, i + 1)
        db.commit()
        late = f"M1,测试档口,菜品1,7,{DAY + timedelta(days=ahead)} 11:00:00\n"
        correct = f"M1,测试档口,菜品1,7,{DAY} 11:00:00\n"
        rows = correct + late if valid_first else late + correct
        with patch.object(data, "business_now", return_value=datetime.combine(DAY, datetime.min.time())):
            result = data.import_csv(db, "orders", (ORDERS + rows).encode(), user=user)
        assert result["imported"] == result["error_count"] == 1
        assert result["errors"][0]["row"] == (3 if valid_first else 2)
        assert overview(db, None, None)["range"]["end"] == str(DAY)
        for dish_id in (1, 2, None):
            run = run_forecast(db, dish_id, 7, 1.1)
            assert get_run(db, run["run_id"])["target_end"] == str(DAY)


def correction(preview, new):
    return {"order_no": preview["order_no"], "order_id": preview["order_id"],
            "expected_time": preview["dining_time"], "expected_generation": preview["generation"],
            "dining_time": str(new)}


@settings(max_examples=12, deadline=None)
@given(offset=st.integers(1, 150), hour=st.integers(0, 23), stale=st.booleans())
@example(offset=1, hour=23, stale=True)
def test_order_time_correction_refreshes_both_days_and_rejects_stale_or_cross_dataset_input(offset, hour, stale):
    with working_db() as (db, user):
        before = data.order_time(db, "1")
        old = overview(db, DAY, DAY)
        new_day = DAY - timedelta(days=offset)
        new = datetime.combine(new_day, datetime.min.time()).replace(hour=hour)
        payload = correction(before, new)
        if stale:
            advance_generation(db)
            db.commit()
            with pytest.raises(BizException) as error:
                data.correct_order_time(db, user, **payload)
            assert error.value.http_status == 409
            db.rollback()
            payload = correction(data.order_time(db, "1"), new)
        result = data.correct_order_time(db, user, **payload)
        assert result["dining_time"] == str(new)
        assert overview(db, DAY, DAY)["kpis"]["orders"]["value"] == 0
        assert overview(db, new_day, new_day)["kpis"]["revenue"]["value"] == old["kpis"]["revenue"]["value"]
        assert db.execute(text("SELECT day,hour,orders,cents FROM sales_by_hour")).all() == [(str(new_day), hour, 1, 400)]
        assert db.execute(text("SELECT day,quantity,cents FROM sales_by_dish")).all() == [(str(new_day), 2, 400)]
        with pytest.raises(BizException) as error:
            data.correct_order_time(db, user, **payload)
        assert error.value.http_status == 409
        db.rollback()
        assert db.scalars(select(OperationLog.action)).all() == ["data.correct_time"]


@settings(max_examples=6, deadline=None)
@given(operation=st.sampled_from(["order", "review"]), stage=st.sampled_from(["audit", "after_flush", "commit"]))
def test_interrupted_import_or_correction_is_atomic(operation, stage):
    with working_db() as (db, user):
        before = data.order_time(db, "1")
        old = overview(db, DAY, DAY)
        def abort(*_):
            raise RuntimeError("模拟写入中断")

        def reject_audit(_conn, _cursor, stmt, *_):
            if stmt.startswith("INSERT INTO operation_log"):
                abort()

        if stage == "audit":
            event.listen(db.get_bind(), "before_cursor_execute", reject_audit)
        elif stage == "after_flush":
            event.listen(db, "after_flush_postexec", abort, once=True)
        else:
            event.listen(db.get_bind(), "commit", abort, once=True)
        with pytest.raises(RuntimeError, match="模拟写入中断"):
            if operation == "order":
                data.correct_order_time(db, user, **correction(before, DAY - timedelta(days=2)))
            else:
                data.import_csv(db, "reviews", (REVIEWS + "测试档口,菜品1,5,好,2025-02-25,X").encode(), user=user)
        db.close()
        db.get_bind().dispose()
        with Session(db.get_bind()) as fresh:
            assert data.order_time(fresh, "1") == before
            assert overview(fresh, DAY, DAY) == old
            assert fresh.scalar(select(func.count(Review.id))) == 0
            assert fresh.scalar(select(func.count(OperationLog.id))) == 0


def test_correct_bad_legacy_timestamp_and_select_history_without_losing_orders(client_factory):
    client, engine = client_factory()
    admin = login_headers(client)
    viewer = login_headers(client, "viewer")
    with Session(engine) as db:
        catalog(db)
        for i in range(56):
            for dish in (1, 2):
                sale(db, DAY - timedelta(days=i), 1, 2*i + dish, dish=dish)
        sale(db, date(2035, 2, 25), 2, "BAD")
        db.commit()
    client.headers.update(admin)
    lookup, update_url = "/api/data/orders/lookup", "/api/data/orders/time"
    info = {"order_no": "BAD"}
    assert client.post(lookup, json=info, headers=viewer).status_code == 403
    preview = client.post(lookup, json=info).json()["data"]
    payload = correction(preview, "2025-02-25 13:00:00")
    assert client.post(update_url, json=payload, headers=viewer).status_code == 403
    assert client.post(update_url, json={**payload, "dining_time": "9999-12-31"}).status_code == 400
    runs = "/api/forecast/runs"
    assert client.post(runs, json={"horizon": 7, "dish_id": 2}).status_code == 200
    assert client.post(runs, json={"horizon": 7}).status_code == 400
    period = {"start": "2025-01-01", "end": "2025-02-25", "horizon": 7}
    assert client.post(runs, json=period).status_code == 200
    assert client.post(runs, json={"start": "2025-01-01"}).status_code == 400
    assert client.post(update_url, json=payload).status_code == 200
    assert client.post(update_url, json=payload).status_code == 409
    for dish in (1, 2, None):
        assert client.post(runs, json={"horizon": 7, "dish_id": dish}).status_code == 200
    with Session(engine) as db:
        assert db.scalar(select(func.count(Order.id))) == 113
        assert db.scalar(select(func.max(Order.dining_time))).date() == DAY


def test_bad_order_can_be_repaired_in_the_same_file_without_overwriting_saved_orders(client_factory):
    client, engine = client_factory()
    client.headers.update(login_headers(client))
    with Session(engine) as db:
        catalog(db)
        db.commit()
    raw = ORDERS + "A,测试档口,菜品1,2,2099-01-01\nB,测试档口,菜品2,4,2025-02-25\n"
    first = upload(client, "orders", raw).json()["data"]
    assert first["imported"] == 1 and "不能晚于" in first["errors"][0]["msg"]
    second = upload(client, "orders", raw.replace("2099", "2025")).json()["data"]
    assert second["imported"] == 1 and "订单号重复" in second["errors"][0]["msg"]
    with Session(engine) as db:
        assert db.scalar(select(func.count(Order.id))) == 2
        assert db.scalar(select(func.sum(Order.amount))) == 12
