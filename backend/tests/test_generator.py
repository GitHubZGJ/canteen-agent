"""生成器测试：小规模确定性复现 + 数据完整性 + reset 行为。"""
from contextlib import contextmanager
from datetime import date

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.orm import Session

from app.core.database import Base
from app.core.exceptions import BizException
from app.models import (
    Canteen,
    DatasetOrigin,
    Dish,
    ForecastResult,
    ForecastRun,
    Order,
    OrderItem,
    Review,
    Stall,
    WasteRecord,
)
from app.services.simulation import generate, reset_business_data
from scripts.benchmark_workflows import business_digest
from tests.factories import database


@contextmanager
def file_session(tmp_path, name):
    engine = database(tmp_path / f"{name}.db")
    try:
        with Session(engine, expire_on_commit=False) as db:
            db.execute(text("PRAGMA foreign_keys=ON"))
            yield db
    finally:
        engine.dispose()


def test_deterministic(tmp_path):
    with file_session(tmp_path, "a") as first, file_session(tmp_path, "b") as second:
        counts = generate(first, days=7, seed=42)
        assert generate(second, days=7, seed=42) == counts
        assert counts["dish"] == 120 and counts["waste_record"] == 120 * 7
        assert counts["order_item"] >= counts["orders"] > 0
        assert business_digest(first) == business_digest(second)


def test_different_seed_differs(tmp_path):
    with file_session(tmp_path, "a") as db:
        generate(db, days=7, seed=42)
        first = business_digest(db)
        generate(db, days=7, seed=43, reset=True)
        assert business_digest(db) != first


def test_reset_clears_business_keeps_structure(tmp_path):
    with file_session(tmp_path, "a") as db:
        generate(db, days=3, seed=42)
        reset_business_data(db)
        for model in (Canteen, Stall, Dish, Order, OrderItem, Review, WasteRecord, DatasetOrigin):
            assert db.scalar(select(model.id).limit(1)) is None


@settings(max_examples=6, deadline=None)
@given(seed=st.integers(1, 1000), abort_on=st.integers(1, 4))
@example(seed=42, abort_on=4)
def test_interrupted_rebuild_preserves_previous_generation(seed, abort_on):
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.execute(text("PRAGMA foreign_keys=ON"))
            generate(db, days=1, seed=seed)
            before = business_digest(db)
            token = db.scalar(text("SELECT token FROM analytics_revision"))
            events = []

            def interrupt(day, count, total):
                events.append((day, count))
                assert total == sum(n for _, n in events)
                if len(events) == abort_on:
                    if abort_on == 4:
                        # 至少有一个完整的 5000 单批次已经写入，仍必须整笔回滚。
                        assert db.scalar(text("SELECT count(*) FROM orders")) >= 5000
                    raise RuntimeError("模拟中断")

            with pytest.raises(RuntimeError, match="模拟中断"):
                generate(db, days=4, seed=seed + 1, reset=True, progress=interrupt)
            assert len(events) == abort_on and business_digest(db) == before
            assert db.scalar(text("SELECT token FROM analytics_revision")) == token
            assert db.get(DatasetOrigin, 1).details["seed"] == seed
            assert db.scalar(select(Canteen.id).limit(1)) == 1
    finally:
        engine.dispose()


def test_reset_keeps_foreign_keys_and_run_history(tmp_path):
    with file_session(tmp_path, "history") as db:
        day = date(2026, 11, 6)
        generate(db, days=1)
        db.add(ForecastRun(dish_id=1, model="历史", target_start=day, target_end=day))
        db.commit()
        generate(db, days=1, seed=22, reset=True)
        assert db.scalar(select(ForecastRun.dish_id)) == 1
        assert db.execute(text("PRAGMA foreign_key_check")).all() == []


@settings(max_examples=12, deadline=None)
@given(dish_id=st.integers(1, 120), seed=st.integers(1, 999), in_transaction=st.booleans(),
       change=st.sampled_from(["none", "dish", "stall", "canteen", "extra"]))
@example(dish_id=1, seed=22, in_transaction=False, change="none")
@example(dish_id=120, seed=1, in_transaction=True, change="none")
@example(dish_id=1, seed=2, in_transaction=False, change="extra")
def test_rebuild_preserves_forecast_identity_or_rolls_back(dish_id, seed, in_transaction, change):
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            db.execute(text("PRAGMA foreign_keys=ON"))
            day = date(2026, 11, 6)
            generate(db, days=1, seed=0)
            if change == "extra":
                dish_id = 121
                db.add(Dish(id=dish_id, stall_id=1, name="自定义菜", category="其他", price=5, cost=3))
            elif change != "none":
                dish = db.get(Dish, dish_id)
                stall = db.get(Stall, dish.stall_id)
                entity = {"dish": dish, "stall": stall, "canteen": db.get(Canteen, stall.canteen_id)}[change]
                entity.name = "不同的历史对象"
            db.flush()
            # 全菜单回测的运行没有单菜品编号，身份校验也必须覆盖结果点。
            run = ForecastRun(dish_id=None, model="历史", target_start=day, target_end=day)
            db.add(run)
            db.flush()
            db.add(ForecastResult(run_id=run.id, dish_id=dish_id, date=day, slot="lunch",
                                  predicted_qty=4, actual_qty=3, lower=2, upper=6))
            db.commit()
            before = db.scalar(text("SELECT token FROM analytics_revision"))
            previous = db.execute(text("SELECT count(*), sum(cents) FROM sales_by_hour")).one()
            if in_transaction:
                db.execute(update(DatasetOrigin).values(source="csv"))
            if change == "none":
                generate(db, days=1, seed=seed, reset=True)
                assert db.scalar(text("SELECT token FROM analytics_revision")) != before
            else:
                with pytest.raises(BizException, match="已保留原数据"):
                    generate(db, days=1, seed=seed, reset=True)
                assert db.scalar(text("SELECT token FROM analytics_revision")) == before
                assert db.execute(text("SELECT count(*), sum(cents) FROM sales_by_hour")).one() == previous
            db.expire_all()
            origin = db.get(DatasetOrigin, 1)
            assert origin.source == "generated"
            assert origin.details["seed"] == (seed if change == "none" else 0)
            assert db.execute(select(ForecastResult.dish_id, ForecastResult.actual_qty)).one() == (dish_id, 3)
            assert db.scalar(text("PRAGMA foreign_keys")) == 1
            assert db.scalar(text("PRAGMA defer_foreign_keys")) == 0
            assert not db.execute(text("PRAGMA foreign_key_check")).all()
    finally:
        engine.dispose()


@settings(max_examples=14, deadline=None)
@given(table=st.sampled_from(["canteen", "stall", "dish", "orders", "order_item", "review", "waste_record"]),
       batched=st.booleans())
def test_silently_skipped_insert_cannot_commit_incomplete_dataset(table, batched):
    engine = create_engine("sqlite://", use_insertmanyvalues=batched)
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.execute(text("PRAGMA foreign_keys=ON"))
            generate(db, days=1, seed=42)
            before = business_digest(db)
            token = db.scalar(text("SELECT token FROM analytics_revision"))
            # 触发器跳过一行时数据库不一定报错，缺行也不能让生成请求成功。
            db.execute(text(f"CREATE TRIGGER skip_row BEFORE INSERT ON {table} WHEN NEW.id=1 "
                            "BEGIN SELECT RAISE(IGNORE); END"))
            with pytest.raises(RuntimeError, match=f"批量写入不完整：{table}"):
                generate(db, days=1, seed=43, reset=True)
            assert business_digest(db) == before
            assert db.scalar(text("SELECT token FROM analytics_revision")) == token
            assert db.get(DatasetOrigin, 1).details["seed"] == 42
            assert db.scalar(text("PRAGMA foreign_keys")) == 1
            assert db.scalar(text("PRAGMA defer_foreign_keys")) == 0
    finally:
        engine.dispose()
