"""事务、跨连接失效以及并发读快照的数据库级检验。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.analytics_cache import cached_analysis
from app.core.database import Base
from app.models import Canteen, DatasetOrigin, Dish, Stall
from app.services import dashboard_service, data_service, dish_service, report_service
from app.services.simulation import generate
from tests.factories import catalog, database, sale


@cached_analysis
def names(db):
    return list(db.scalars(select(Canteen.name).order_by(Canteen.id)))


@settings(max_examples=20, deadline=None)
@given(steps=st.lists(st.tuples(st.sampled_from(["insert", "delete", "update"]), st.booleans()),
                      min_size=1, max_size=12))
@example(steps=[("insert", True), ("update", False), ("delete", True)])
def test_external_commits_and_rollbacks_follow_exact_state(steps):
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "one.db"
        engine = database(path)
        other = database(Path(tmp) / "two.db")
        try:
            expected = []
            for i, (action, commit) in enumerate(steps):
                with Session(engine) as db, Session(other) as isolated:
                    assert names(db) == expected
                    names(db).append("调用方修改")
                    assert names(isolated) == []
                    value = f"食堂{i}"
                    if action == "insert":
                        db.execute(text("INSERT INTO canteen (name,location) VALUES (:v,'')"), {"v": value})
                        working = [*expected, value]
                    elif action == "update" and expected:
                        db.execute(text("UPDATE canteen SET name=:v WHERE name=:old"),
                                   {"v": value, "old": expected[-1]})
                        working = [*expected[:-1], value]
                    elif action == "delete" and expected:
                        db.execute(text("DELETE FROM canteen WHERE name=:old"), {"old": expected[-1]})
                        working = expected[:-1]
                    else:
                        working = expected.copy()
                    assert names(db) == working
                    with Session(engine) as external:
                        assert names(external) == expected
                    if commit:
                        db.commit()
                        expected = working
                    else:
                        db.rollback()
                with Session(engine) as reader:
                    assert names(reader) == expected
        finally:
            engine.dispose()
            other.dispose()


def test_commit_during_read_cannot_mix_snapshots(tmp_path):
    engine = database(tmp_path / "shared.db")
    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA journal_mode=WAL")
        conn.exec_driver_sql("INSERT INTO canteen (name,location) VALUES ('旧','')")
    started, committed = Event(), Event()

    @cached_analysis
    def read_pair(db):
        stmt = select(Canteen.name)
        first = db.scalar(stmt)
        started.set()
        assert committed.wait(5)
        return [first, db.scalar(stmt)]

    def reader():
        with Session(engine) as db:
            return read_pair(db)

    try:
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(reader)
            assert started.wait(5)
            with engine.begin() as conn:
                conn.exec_driver_sql("UPDATE canteen SET name='新'")
            committed.set()
            assert pending.result(timeout=5) == ["旧", "旧"]
        assert reader() == ["新", "新"]
    finally:
        committed.set()
        engine.dispose()


@settings(max_examples=8, deadline=None)
@given(component=st.sampled_from(["trend", "heatmap"]), shift=st.integers(1, 90))
def test_default_range_and_hourly_facts_share_one_snapshot(component, shift):
    original = dashboard_service.resolve_range
    read = getattr(dashboard_service, component)
    day = date(2026, 11, 6)
    moved = day + timedelta(days=shift)
    with TemporaryDirectory() as tmp:
        engine = database(Path(tmp) / "hourly.db")

        def move_order_after_range(*args):
            bounds = original(*args)
            with engine.begin() as writer:
                writer.exec_driver_sql("UPDATE orders SET dining_time=?", (f"{moved} 12:00:00",))
            return bounds

        try:
            with engine.begin() as conn:
                conn.exec_driver_sql("PRAGMA journal_mode=WAL")
            with Session(engine) as db:
                catalog(db)
                sale(db, day, 1, 1)
                db.commit()
                with patch.object(dashboard_service, "resolve_range", move_order_after_range):
                    previous = read(db, None, None)
                for result, expected in [(previous, day), (read(db, None, None), moved)]:
                    assert result["range"]["end"] == str(expected)
                    if component == "trend":
                        assert result["items"][-1]["orders"] == 1
                    else:
                        assert result["data"] == [[0, expected.weekday(), 1]]
        finally:
            engine.dispose()


@settings(max_examples=6, deadline=None)
@given(suffix=st.text(alphabet="新甲乙丙丁", min_size=1, max_size=5))
def test_identity_map_cannot_pollute_shared_dish_cache(suffix):
    with TemporaryDirectory() as tmp:
        engine = database(Path(tmp) / "dish.db")
        day = date(2026, 11, 6)
        try:
            with Session(engine, expire_on_commit=False) as db:
                catalog(db)
                db.commit()
                dish, stall = db.get(Dish, 1), db.get(Stall, 1)
                with engine.begin() as writer:
                    writer.exec_driver_sql("UPDATE dish SET name=? WHERE id=1", ("菜"+suffix,))
                    writer.exec_driver_sql("UPDATE stall SET name=? WHERE id=1", ("档"+suffix,))
                assert dish.name == "菜品1" and stall.name == "测试档口"
                detail = dish_service.dish_analysis(db, 1, day, day)
                assert detail["dish"]["name"] == "菜" + suffix
                assert detail["dish"]["stall_name"] == "档" + suffix
            with Session(engine) as fresh:
                assert dish_service.dish_analysis(fresh, 1, day, day) == detail
        finally:
            engine.dispose()


@settings(max_examples=6, deadline=None)
@given(before=st.integers(1, 10), extra=st.integers(1, 100))
@example(before=2, extra=3)
def test_report_reads_one_snapshot_across_sections(before, extra):
    day = date(2026, 11, 6)
    with TemporaryDirectory() as tmp:
        engine = database(Path(tmp) / "weekly.db")
        original = dashboard_service.overview

        def overview_then_commit(*args):
            result = original(*args)
            with engine.begin() as writer:
                writer.exec_driver_sql("UPDATE order_item SET quantity=?, amount=?",
                                       (before + extra, 2 * (before + extra)))
                writer.exec_driver_sql("UPDATE orders SET amount=?", (2 * (before + extra),))
            return result

        try:
            with engine.begin() as conn:
                conn.exec_driver_sql("PRAGMA journal_mode=WAL")
            with Session(engine) as db:
                catalog(db)
                sale(db, day, before, 1)
                db.commit()
                with patch.object(dashboard_service, "overview", overview_then_commit):
                    md = report_service.generate_weekly(db)["content_md"]
                assert f"| 营收 | ¥{2 * before:.1f} |" in md
                assert f"测试档口：¥{2 * before:.1f}\n" in md
                assert original(db, day, day)["kpis"]["revenue"]["value"] == 2 * (before + extra)
        finally:
            engine.dispose()


@settings(max_examples=6, deadline=None)
@given(kind=st.sampled_from(["dishes", "orders", "reviews"]), valid=st.booleans())
def test_report_origin_follows_only_accepted_batches_and_preserves_archives(kind, valid):
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            day = date(2026, 11, 6)
            old = report_service.generate_weekly(db, day, 1)
            assert "来源待确认" in old["content_md"]
            generate(db, days=1, seed=42, end_date=day)
            sample = report_service.generate_weekly(db)
            assert "数据为模拟数据" in sample["content_md"]
            stall = "川湘风味" if valid else "未知档口"
            csv = {
                "dishes": f"stall_name,name,price,cost\n{stall},新菜,8,4",
                "orders": f"order_no,stall_name,dish_name,quantity,dining_time\nA,{stall},宫保鸡丁,1,{day}",
                "reviews": f"stall_name,dish_name,rating,created_at\n{stall},宫保鸡丁,4,{day}",
            }[kind]
            assert data_service.import_csv(db, kind, csv.encode())["imported"] == int(valid)
            current = report_service.generate_weekly(db)
            assert ("含 CSV 导入记录" in current["content_md"]) is valid
            assert ("数据为模拟数据" in current["content_md"]) is not valid
            if valid:
                assert db.get(DatasetOrigin, 1).details == {"kind": kind, "rows": 1}
            generate(db, days=1, seed=43, end_date=day, reset=True)
            assert db.get(DatasetOrigin, 1).details["seed"] == 43
            for report in (old, sample, current):
                assert report_service.get_report(db, report["id"]) == report
    finally:
        engine.dispose()
