"""无迁移编号的旧库只有在结构和数据完整时才能接管。"""
from unittest.mock import patch

import pytest
from alembic.config import Config
from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import create_engine, event, inspect

from alembic import command
from app import models  # noqa: F401  注册完整 ORM 元数据
from app.core.config import BACKEND_DIR
from app.core.database import Base
from app.core.migrations import (
    ACTUALS,
    DATASET_INTEGRITY,
    DATASET_ORIGIN,
    DISH_POINTS,
    INITIAL,
    SALES,
    SESSION_REVOCATION,
    SESSION_VERSION,
    UPDATE_GUARDS,
    upgrade_database,
)


def database():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


@settings(max_examples=24, deadline=None)
@given(revision=st.sampled_from([INITIAL, DISH_POINTS, "94f16c073a21", "b9c4a7615d02",
                                ACTUALS, SALES, UPDATE_GUARDS, SESSION_VERSION, DATASET_ORIGIN, DATASET_INTEGRITY,
                                SESSION_REVOCATION, "orm"]),
       empty_version_table=st.booleans())
def test_known_layouts_upgrade_without_losing_data(revision, empty_version_table):
    engine = database()
    try:
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        if revision == "orm":
            Base.metadata.create_all(engine)
        else:
            with patch("app.core.database.engine", engine):
                command.upgrade(cfg, revision)
        with engine.begin() as conn:
            if empty_version_table:
                conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
                conn.exec_driver_sql("DELETE FROM alembic_version")
            else:
                conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
            conn.exec_driver_sql("INSERT INTO user(username,role,password_hash) VALUES ('保留的用户','viewer','unused')")

        upgrade_database(engine)
        upgrade_database(engine)
        with engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT username FROM user").all() == [("保留的用户",)]
            assert conn.exec_driver_sql("SELECT length(token) FROM analytics_revision").all() == [(16,)]
            assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == SESSION_REVOCATION
            assert conn.exec_driver_sql("SELECT count(*) FROM dataset_origin").scalar_one() == 0
            assert conn.exec_driver_sql("SELECT session_version FROM user").scalar_one() == 0
            assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            assert "actual_qty" in {c["name"] for c in inspect(conn).get_columns("forecast_result")}
    finally:
        engine.dispose()


@pytest.mark.parametrize("mutation", [
    "CREATE TABLE unrelated (id INTEGER)",
    "DROP INDEX ix_order_item_dish_id",
    "ALTER TABLE dish ADD COLUMN unknown VARCHAR",
    "CREATE VIEW operator_view AS SELECT id FROM dish",
    "CREATE TRIGGER local_hook AFTER INSERT ON dish BEGIN SELECT 1; END",
    "UPDATE analytics_revision SET token=x'0102'",
    "INSERT INTO stall (id,canteen_id,name,category) VALUES (1,999,'孤立档口','测试')",
])
def test_unknown_or_inconsistent_layout_is_left_untouched(mutation):
    _reject_unchanged(mutation)


@settings(max_examples=5, deadline=None)
@given(name=st.sampled_from(["sales_by_hour", "sales_by_dish", "sales_orders_update",
                             "analytics_order_item_insert", "analytics_review_delete"]))
def test_unknown_replacement_is_never_stamped_or_dropped(name):
    if name.startswith("sales_by_"):
        _reject_unchanged(f"DROP VIEW {name}", f"CREATE VIEW {name} AS SELECT 42 AS custom")
    else:
        _reject_unchanged(f"DROP TRIGGER {name}",
                          f"CREATE TRIGGER {name} AFTER INSERT ON dish BEGIN SELECT 1; END")


def _reject_unchanged(*statements):
    # 允许构造历史孤立外键。由迁移入口的 foreign_key_check 识别。
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with engine.begin() as conn:
            for stmt in statements:
                conn.exec_driver_sql(stmt)
            original = list(conn.connection.driver_connection.iterdump())
        with pytest.raises(RuntimeError, match="未标记版本"):
            upgrade_database(engine)
        with engine.connect() as conn:
            assert list(conn.connection.driver_connection.iterdump()) == original
    finally:
        engine.dispose()


@settings(max_examples=6, deadline=None)
@given(empty_marker=st.booleans(), failure=st.sampled_from(["table", "view", "trigger"]))
@example(empty_marker=False, failure="table")
def test_interrupted_upgrade_cannot_leave_a_marker_or_partial_ddl(empty_marker, failure):
    engine = database()
    try:
        Base.metadata.create_all(engine)
        with engine.begin() as conn:
            if empty_marker:
                conn.exec_driver_sql("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
            conn.exec_driver_sql("INSERT INTO user(username,role,password_hash) VALUES ('保留','viewer','unused')")
            original = list(conn.connection.driver_connection.iterdump())
        ddl = {
            "table": "CREATE TABLE partial (id INTEGER)",
            "view": "CREATE VIEW partial AS SELECT id FROM user",
            "trigger": "CREATE TRIGGER partial AFTER INSERT ON user BEGIN SELECT 1; END",
        }
        original_upgrade = command.upgrade
        with patch("app.core.migrations.command.upgrade") as upgrade:
            def fail_after_adoption(cfg, revision):
                if revision == "head":
                    cfg.attributes["connection"].exec_driver_sql(ddl[failure])
                    raise RuntimeError("模拟迁移中断")
                return original_upgrade(cfg, revision)
            upgrade.side_effect = fail_after_adoption
            with pytest.raises(RuntimeError, match="模拟迁移中断"):
                upgrade_database(engine)
        with engine.connect() as conn:
            assert list(conn.connection.driver_connection.iterdump()) == original
        upgrade_database(engine)
        with engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT username FROM user").scalar_one() == "保留"
            assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == SESSION_REVOCATION
    finally:
        engine.dispose()
