"""空库从首份菜品表开始建档，错误行不能生成孤立食堂或档口。"""
import csv
import io

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.exceptions import BizException
from app.models import Canteen, DatasetOrigin, Dish, Stall
from app.services.data_service import import_csv
from scripts.verification import login_headers
from tests.factories import catalog


def dishes(rows):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(["stall_name", "name", "price", "cost", "calories"])
    writer.writerows(rows)
    return buf.getvalue().encode()


def post(client, raw, canteen=None, kind="dishes"):
    form = {"kind": kind}
    if canteen is not None:
        form["canteen_name"] = canteen
    return client.post("/api/data/import", data=form, files={"file": ("data.csv", raw, "text/csv")})


@settings(max_examples=18, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.lists(st.tuples(st.sampled_from(["面点", "砂锅", "小炒,一号"]), st.integers(1, 3),
                          st.sampled_from(["ok", "price", "empty", "nutrition"])), min_size=1, max_size=15))
def test_only_valid_unique_rows_may_create_catalog(client_factory, records):
    _, engine = client_factory()
    expected = set()
    rows = []
    for stall, number, condition in records:
        name = f"菜{number}"
        rows.append((stall, "" if condition == "empty" else name, 0 if condition == "price" else 10,
                     3, "NaN" if condition == "nutrition" else 150))
        if condition == "ok":
            expected.add((stall, name))
    raw = dishes(rows)
    with Session(engine) as db:
        first = import_csv(db, "dishes", raw, canteen_name="  第一食堂  ")
        assert first["imported"] == len(expected)
        assert first["error_count"] == len(rows) - len(expected)
        assert first["created_stalls"] == len({s for s, _ in expected})
        second = import_csv(db, "dishes", raw, canteen_name="第一食堂")
        assert second["imported"] == second["created_stalls"] == 0
        assert db.scalars(select(Canteen.name)).all() == (["第一食堂"] if expected else [])
        assert sorted(db.scalars(select(Stall.name))) == sorted({s for s, _ in expected})
        assert set(db.execute(select(Stall.name, Dish.name).join(Dish)).all()) == expected
        assert (db.scalar(select(DatasetOrigin.source)) == "csv") == bool(expected)


@settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.sampled_from(["", " ", "档" * 65, "甲\n乙", "食堂\t名"]), st.booleans())
def test_bad_catalog_names_cannot_create_any_rows(client_factory, bad, bad_canteen):
    _, engine = client_factory()
    raw = dishes([("档口" if bad_canteen else bad, "菜", 3, 1, 8)])
    with Session(engine) as db:
        if bad_canteen:
            with pytest.raises(BizException):
                import_csv(db, "dishes", raw, canteen_name=bad)
        else:
            result = import_csv(db, "dishes", raw, canteen_name="食堂")
            assert result["imported"] == 0 and result["created_stalls"] == 0
        assert not db.scalar(select(Canteen.id)) and not db.scalar(select(Stall.id))


def test_first_catalog_is_opt_in_and_orders_reconcile(client_factory):
    client, engine = client_factory()
    client.headers.update(login_headers(client))
    raw = dishes([("面食", "青菜面", "9.50", 3, 330)])
    assert post(client, raw).json()["data"]["imported"] == 0
    assert post(client, raw, "北苑").json()["data"]["created_stalls"] == 1
    order = "order_no,stall_name,dish_name,quantity,dining_time\nN01,面食,青菜面,3,2026-10-03 12:00:00\n".encode()
    assert post(client, order, "北苑", "orders").status_code == 400
    assert post(client, order, kind="orders").json()["data"]["imported"] == 1
    kpis = client.get("/api/dashboard/overview").json()["data"]["kpis"]
    assert (kpis["orders"]["value"], kpis["revenue"]["value"]) == (1, 28.5)
    with engine.connect() as conn:
        assert not conn.execute(text("pragma foreign_key_check")).first()


def test_cannot_steal_another_canteens_stall(client_factory):
    _, engine = client_factory()
    with Session(engine) as db:
        catalog(db)
        db.commit()
        raw = dishes([("测试档口", "新品", 5, 1, 250)])
        result = import_csv(db, "dishes", raw, canteen_name="另一食堂")
        assert result["imported"] == 0 and "其他食堂" in result["errors"][0]["msg"]
        assert db.scalars(select(Canteen.name)).all() == ["测试食堂"]
        assert len(db.scalars(select(Dish.id)).all()) == 2


def test_database_failure_rolls_back_catalog_and_audit(client_factory):
    client, engine = client_factory()
    client.headers.update(login_headers(client))
    with engine.begin() as conn:
        conn.execute(text("CREATE TRIGGER fail_insert BEFORE INSERT ON dish "
                          "BEGIN SELECT RAISE(ABORT, 'injected'); END"))
    response = post(client, dishes([("面点", "包子", 3, 1, 150)]), "一食堂")
    assert response.status_code == 400 and "回滚" in response.json()["msg"]
    with engine.connect() as conn:
        for table in ("canteen", "stall", "dish", "operation_log", "dataset_origin"):
            assert conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one() == 0
