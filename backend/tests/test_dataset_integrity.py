"""发布回归。用独立 SQLite 连接精确安排读、重建和写入的顺序，不依赖 sleep。"""
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest
from alembic.config import Config
from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import Session

from alembic import command
from app.core.config import BACKEND_DIR
from app.core.exceptions import BizException
from app.core.migrations import DATASET_ORIGIN, SESSION_REVOCATION, upgrade_database
from app.models import (
    Dish,
    ForecastResult,
    ForecastRun,
    OperationLog,
    OptimizationRun,
    Review,
    SuggestionEffect,
    User,
)
from app.services import forecast_service, optimization_service
from app.services import suggestion_service as tickets
from app.services.data_service import import_csv
from app.services.dataset import SourceVersion, generation
from app.services.report_service import generate_weekly
from app.services.simulation import generate
from tests.factories import catalog, database, sale

DAY = date(2025, 2, 25)


@contextmanager
def workspace():
    with TemporaryDirectory() as tmp:
        engine = database(Path(tmp) / "real.db")
        try:
            with Session(engine, expire_on_commit=False) as db:
                db.execute(text("PRAGMA journal_mode=WAL"))
                db.execute(text("PRAGMA foreign_keys=ON"))
                user = User(username="manager", role="manager", password_hash="unused")
                db.add(user)
                catalog(db)
                for i in range(56):
                    sale(db, DAY - timedelta(days=i), 37, i + 1)
                db.commit()
                yield db, user
        finally:
            engine.dispose()


def run_analysis(db, user, kind):
    if kind == "menu":
        return optimization_service.run_optimization(db, None, [], 30, user=user)
    return forecast_service.run_forecast(db, 1 if kind == "single" else None, 7, 1.1, user=user)


@settings(max_examples=10, deadline=None)
@given(kind=st.sampled_from(["single", "all", "menu"]),
       change=st.sampled_from(["rebuild", "rename", "rollback"]), warm=st.booleans())
@example(kind="single", change="rebuild", warm=False)
@example(kind="all", change="rebuild", warm=True)
@example(kind="menu", change="rebuild", warm=False)
def test_writes_recheck_the_version_after_computation(kind, change, warm):
    with workspace() as (db, user):
        if warm and kind != "menu":
            forecast_service._calculate(db, 1 if kind == "single" else None, 7, 1.1, None, None)
        original = SourceVersion.lock_and_verify

        def interleave(version, reader):
            with Session(reader.get_bind()) as writer:
                if change == "rebuild":
                    generate(writer, days=1, reset=True)
                    assert writer.get(Dish, 1).name == "宫保鸡丁"
                else:
                    writer.execute(update(Dish).where(Dish.id == 1).values(name="另一道菜"))
                    writer.rollback() if change == "rollback" else writer.commit()
            original(version, reader)

        with patch.object(SourceVersion, "lock_and_verify", interleave):
            if change == "rollback":
                assert run_analysis(db, user, kind)["run_id"] == 1
            else:
                with pytest.raises(BizException) as error:
                    run_analysis(db, user, kind)
                assert error.value.http_status == 409
                db.rollback()
        with Session(db.get_bind()) as fresh:
            expected = int(change == "rollback")
            for model in (ForecastRun, OptimizationRun, OperationLog, ForecastResult):
                rows = fresh.scalar(select(func.count()).select_from(model))
                if model == OperationLog:
                    assert rows == expected
                elif model == OptimizationRun:
                    assert rows == expected * (kind == "menu")
                elif model == ForecastRun:
                    assert rows == expected * (kind != "menu")
                else:
                    assert rows == expected * {"menu": 0, "single": 21, "all": 42}[kind]
            assert not fresh.execute(text("PRAGMA foreign_key_check")).all()


@settings(max_examples=6, deadline=None)
@given(dish=st.sampled_from([1, None]), suffix=st.text(alphabet="甲乙丙丁", min_size=1, max_size=6))
def test_names_and_quantities_are_snapshotted_together(dish, suffix):
    with workspace() as (db, user):
        run_id = forecast_service.run_forecast(db, dish, 7, 1.1, user=user)["run_id"]
        original = forecast_service.get_run(db, run_id)
        assert sum(p["actual"] for s in original["series"] for p in s["points"]) == 259
        db.execute(update(Dish).where(Dish.id == 1).values(name="新菜名" + suffix))
        db.commit()
        assert forecast_service.get_run(db, run_id) == original
        before = generation(db)
        with pytest.raises(BizException, match="已保留原数据"):
            generate(db, days=1, reset=True)
        assert generation(db) == before
        assert forecast_service.get_run(db, run_id) == original


@settings(max_examples=10, deadline=None)
@given(stage=st.sampled_from(["draft", "approved", "in_progress", "closed", "rejected"]),
       resets=st.integers(1, 2))
@example(stage="in_progress", resets=1)
def test_rebuild_archives_workflow_and_excludes_it_from_current_reports(stage, resets):
    with workspace() as (db, user):
        run = run_analysis(db, user, "menu")
        ticket = tickets.create_suggestion(db, user, "menu_change", "套餐调整", {"dish_id": 1}, run["run_id"])
        sid = ticket["id"]
        if stage != "draft":
            tickets.review(db, sid, user, stage != "rejected", "")
        if stage in ("in_progress", "closed"):
            tickets.execute(db, sid, user, "")
        if stage == "closed":
            tickets.evaluate(db, sid, user, "")
        original = tickets.detail(db, sid)
        assert original["status"] == stage and not original["archived"]
        for n in range(resets):
            generate(db, days=1, reset=True, seed=n)
            assert generation(db) == n + 1
            assert tickets.detail(db, sid) == {**original, "archived": True}
            assert tickets.list_suggestions(db, None, 1, 10)["items"][0]["archived"]
            for action in (
                lambda: tickets.review(db, sid, user, True, ""),
                lambda: tickets.review(db, sid, user, False, ""),
                lambda: tickets.execute(db, sid, user, ""),
                lambda: tickets.evaluate(db, sid, user, ""),
                lambda: tickets.create_suggestion(db, user, "other", "旧优化", {}, run["run_id"]),
            ):
                with pytest.raises(BizException) as error:
                    action()
                assert error.value.http_status == 409
                db.rollback()
            assert tickets.detail(db, sid) == {**original, "archived": True}
            assert db.scalar(select(func.count()).select_from(SuggestionEffect)) == len(original["effects"])
            assert "暂无工单" in generate_weekly(db)["content_md"]
        new = tickets.create_suggestion(db, user, "other", "新工单", {})
        assert tickets.review(db, new["id"], user, True, "")["status"] == "approved"


@settings(max_examples=5, deadline=None)
@given(qty=st.integers(1, 50))
def test_incremental_import_retains_evaluation_eligibility(qty):
    with workspace() as (db, user):
        sid = tickets.create_suggestion(db, user, "other", "追加样本", {})["id"]
        tickets.review(db, sid, user, True, "")
        tickets.execute(db, sid, user, "")
        first = generation(db)
        csv = f"order_no,stall_name,dish_name,quantity,dining_time\nADD,测试档口,菜品1,{qty},2025-02-25 12:00"
        assert import_csv(db, "orders", csv.encode(), user=user)["imported"] == 1
        assert generation(db) == first
        result = tickets.evaluate(db, sid, user, "")
        assert result["status"] == "closed" and not result["archived"]
        revenue = next(e for e in result["effects"] if e["metric"] == "revenue")
        assert revenue["delta"] == qty * 2


def test_upgrade_retains_legacy_tickets_and_reviews_without_assuming_ownership():
    engine = create_engine("sqlite://")
    try:
        with patch("app.core.database.engine", engine):
            command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), DATASET_ORIGIN)
        with Session(engine) as db:
            catalog(db)
            db.execute(text("INSERT INTO user(id, username, role, password_hash) VALUES (1, 'old', 'manager', 'x')"))
            db.execute(text("INSERT INTO suggestion(id,type,title,content_json,status,created_by,evaluate_after_days) "
                            "VALUES (1,'other','旧工单','{}','draft',1,14)"))
            db.execute(text("INSERT INTO review(dish_id,rating,content,tags,sentiment,created_at) "
                            "VALUES (1,5,'好吃','[]','pos','2025-02-25 00:00:00')"))
            db.commit()
        upgrade_database(engine)
        upgrade_database(engine)
        with Session(engine) as db:
            assert db.scalar(text("SELECT version_num FROM alembic_version")) == SESSION_REVOCATION
            old = tickets.detail(db, 1)
            assert old["title"] == "旧工单" and old["archived"]
            with pytest.raises(BizException, match="来源未确认"):
                tickets.review(db, 1, db.get(User, 1), True, "")
            db.rollback()
            raw = "stall_name,dish_name,rating,content,created_at\n测试档口,菜品1,5,好吃,2025-02-25"
            assert import_csv(db, "reviews", raw.encode())["imported"] == 0
            assert db.scalar(select(func.count()).select_from(Review)) == 1
            assert db.scalar(select(Review.import_key)) is None
            assert not db.execute(text("PRAGMA foreign_key_check")).all()
    finally:
        engine.dispose()
