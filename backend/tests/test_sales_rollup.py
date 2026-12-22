"""不依赖缓存实现的 SQL 对账。名称相同的快照和实时聚合必须可互换。"""
from datetime import date, timedelta
from unittest.mock import patch

from alembic.config import Config
from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from alembic import command
from app.core.config import BACKEND_DIR
from app.core.database import Base
from app.core.migrations import SALES, upgrade_database
from app.core.sales_rollup import refresh_sales
from app.services.dashboard_service import summary
from tests.factories import catalog, sale

START = date(2026, 10, 30)
END = date(2026, 11, 1)


def _compare(db):
    def rows(sql):
        return db.execute(text(sql)).all()

    expected = rows("""
        SELECT date(o.dining_time), o.stall_id, i.dish_id,
               CASE WHEN strftime('%H',o.dining_time) BETWEEN '07' AND '09' THEN 'breakfast'
                    WHEN strftime('%H',o.dining_time) BETWEEN '11' AND '13' THEN 'lunch'
                    WHEN strftime('%H',o.dining_time) BETWEEN '17' AND '19' THEN 'dinner'
                    ELSE 'other' END, sum(i.quantity), round(sum(i.amount)*100)
        FROM orders o JOIN order_item i ON i.order_id=o.id
        GROUP BY 1,2,3,4 ORDER BY 1,2,3,4""")
    assert rows("SELECT * FROM sales_by_dish ORDER BY 1,2,3,4") == expected
    expected_hours = rows("""
        SELECT date(dining_time), cast(strftime('%H',dining_time) AS INTEGER),
               count(*), round(sum(coalesce((SELECT sum(amount) FROM order_item WHERE order_id=o.id),0))*100)
        FROM orders o GROUP BY 1,2 ORDER BY 1,2""")
    assert rows("SELECT * FROM sales_by_hour ORDER BY 1,2") == expected_hours
    dashboard = summary(db, START, END)
    kpis = dashboard["overview"]["kpis"]
    assert kpis["orders"]["value"] == sum(row[2] for row in expected_hours)
    assert round(kpis["revenue"]["value"] * 100) == sum(row[-1] for row in expected)


def _mutate(db, action, day, hour, qty):
    timestamp = f"{START + timedelta(days=day)} {hour:02d}:15:00"
    statements = {
        "move": "UPDATE orders SET dining_time=:time WHERE id=1",
        "change": "UPDATE order_item SET quantity=:qty, amount=:qty*1.23, price=1.23 WHERE id=1",
        "switch": "UPDATE order_item SET order_id=:target, dish_id=:target WHERE id=1",
        "add": "INSERT INTO order_item(order_id,dish_id,quantity,price,amount) VALUES(1,2,:qty,0.29,:qty*0.29)",
        "remove": "DELETE FROM order_item WHERE order_id=2",
        "delete": "DELETE FROM orders WHERE id=2",
        "replace": ("INSERT OR REPLACE INTO orders(id,order_no,canteen_id,stall_id,channel,"
                    "dining_time,amount,people_count) VALUES(2,'2',1,1,'takeout',:time,0,1)"),
        "replace_item": ("INSERT OR REPLACE INTO order_item(id,order_id,dish_id,quantity,price,amount) "
                         "VALUES(1,:target,1,:qty,5.99,:qty*5.99)"),
    }
    if action == "delete":
        db.execute(text("DELETE FROM order_item WHERE order_id=2"))
    if action in ("switch", "replace_item") and not db.scalar(text("SELECT id FROM orders WHERE id=2")):
        action = "replace"
    db.execute(text(statements[action]), {"time": timestamp, "qty": qty, "target": 1 + qty % 2})


@settings(max_examples=30, deadline=None)
@given(steps=st.lists(st.tuples(
    st.sampled_from(["move", "change", "switch", "add", "remove", "delete", "replace", "replace_item"]),
    st.integers(0, 2), st.sampled_from([0, 6, 7, 9, 10, 11, 13, 14, 16, 17, 19, 20, 23]),
    st.integers(1, 50), st.booleans(), st.booleans(),
), min_size=1, max_size=7))
@example(steps=[("replace", 0, 11, 1, True, False), ("move", 2, 18, 4, False, True)])
@example(steps=[("change", 0, 8, 10, True, True), ("add", 1, 11, 5, True, False),
                ("switch", 2, 12, 5, False, True), ("delete", 2, 12, 1, True, True)])
def test_rollups_match_independent_sql_through_edits_and_rollback(steps):
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.execute(text("PRAGMA foreign_keys=ON"))
            catalog(db)
            sale(db, START, 5, 1, hour=8)
            sale(db, END, 2, 2, hour=19)
            db.flush()
            refresh_sales(db.connection())
            db.commit()
            for action, day, hour, qty, commit, materialize in steps:
                _mutate(db, action, day, hour, qty)
                _compare(db)
                if materialize:
                    refresh_sales(db.connection())
                    assert db.scalar(text("SELECT count(*) FROM sales_dirty_day")) == 0
                    _compare(db)
                db.commit() if commit else db.rollback()
                _compare(db)
    finally:
        engine.dispose()


def test_changed_days_use_order_time_then_item_foreign_key_index():
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with engine.connect() as conn:
            rows = conn.exec_driver_sql(
                "EXPLAIN QUERY PLAN SELECT sum(quantity) FROM sales_by_dish "
                "WHERE day BETWEEN '2026-01-01' AND '2026-11-06' AND dish_id=1")
            plan = "\n".join(r[3] for r in rows)
            assert "ix_sales_dish_day" in plan
            assert "ix_orders_dining_time" in plan and "ix_order_item_order_id" in plan
        Base.metadata.drop_all(engine)
        with engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type IN ('table','view')").all() == []
    finally:
        engine.dispose()


@settings(max_examples=12, deadline=None)
@given(target=st.sampled_from(["order_no", "item_id", "item_rowid"]), commit=st.booleans(),
       legacy=st.booleans())
def test_replace_conflict_invalidates_displaced_day_and_repairs_old_databases(target, commit, legacy):
    engine = create_engine("sqlite://")
    try:
        if legacy:
            with patch("app.core.database.engine", engine):
                command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), SALES)
        else:
            Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.execute(text("PRAGMA foreign_keys=ON"))
            catalog(db)
            sale(db, START, 1, 1)
            sale(db, END, 3, 2)
            db.flush()
            if target == "order_no":
                db.execute(text("DELETE FROM order_item WHERE order_id=2"))
            refresh_sales(db.connection())
            db.commit()
            stmt = {"order_no": "UPDATE OR REPLACE orders SET order_no='2' WHERE id=1",
                    "item_id": "UPDATE OR REPLACE order_item SET id=2 WHERE id=1",
                    "item_rowid": "UPDATE OR REPLACE order_item SET rowid=2 WHERE id=1"}[target]
            db.execute(text(stmt))
            if not legacy:
                _compare(db)
            db.commit() if commit else db.rollback()
        if legacy:
            upgrade_database(engine)
        with Session(engine) as db:
            _compare(db)
            refresh_sales(db.connection())
            _compare(db)
    finally:
        engine.dispose()
