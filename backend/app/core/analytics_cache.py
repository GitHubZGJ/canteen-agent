"""SQLite 分析快照：事务内失效，跨连接可见；进程内仅缓存可重算的 JSON。"""
import json
from collections import OrderedDict
from contextlib import contextmanager
from functools import wraps
from threading import Lock

from sqlalchemy import event, inspect

from app.core.sales_rollup import (
    install_sales_v1,
    install_update_guards_v2,
    uninstall_sales_v1,
    uninstall_update_guards_v2,
)

SOURCES = ("orders", "order_item", "dish", "stall", "canteen", "review", "waste_record")
MAX_ENTRIES = 32
MAX_ENTRY_BYTES = 1_000_000
_entries = OrderedDict()
_lock = Lock()


def install_revision_v1(connection):
    if connection.dialect.name != "sqlite":
        return
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS analytics_revision "
        "(id INTEGER PRIMARY KEY CHECK (id=1), token BLOB NOT NULL)")
    connection.exec_driver_sql("INSERT OR IGNORE INTO analytics_revision VALUES (1, randomblob(16))")
    for table in SOURCES:
        for action in ("insert", "update", "delete"):
            connection.exec_driver_sql(
                f"CREATE TRIGGER IF NOT EXISTS analytics_{table}_{action} AFTER {action} ON {table} "
                "BEGIN UPDATE analytics_revision SET token=randomblob(16) WHERE id=1; END")


def register_schema(metadata):
    @event.listens_for(metadata, "after_create")
    def install(_, connection, **kwargs):
        if connection.dialect.name == "sqlite" and set(SOURCES) <= set(inspect(connection).get_table_names()):
            install_revision_v1(connection)
            install_sales_v1(connection)
            install_update_guards_v2(connection)

    @event.listens_for(metadata, "before_drop")
    def drop_sales(_, connection, tables, **kwargs):
        if {"orders", "order_item"}.intersection(t.name for t in tables):
            uninstall_update_guards_v2(connection)
            uninstall_sales_v1(connection)

    @event.listens_for(metadata, "after_drop")
    def discard(_, connection, **kwargs):
        if connection.dialect.name == "sqlite" and not set(SOURCES).intersection(inspect(connection).get_table_names()):
            connection.exec_driver_sql("DROP TABLE IF EXISTS analytics_revision")


@contextmanager
def read_snapshot(db):
    """SQLite 默认不为 SELECT 开事务；显式快照让多次查询看到相同的提交版本。"""
    db.flush()
    conn = db.connection()
    if conn.dialect.name == "sqlite":
        with conn.begin_nested():
            yield conn
    else:
        yield conn


def consistent_read(fn):
    """给按会话读取的多条查询提供同一快照，不缓存用户或工单数据。"""
    @wraps(fn)
    def wrapper(db, *args, **kwargs):
        with read_snapshot(db):
            return fn(db, *args, **kwargs)
    return wrapper


def cached_analysis(fn):
    """同一 SQLite 快照内读取版本与数据。提交、回滚和跨进程写入均由数据库裁决。"""
    @wraps(fn)
    def wrapper(db, *args, **kwargs):
        with read_snapshot(db) as conn:
            if conn.dialect.name != "sqlite":
                return fn(db, *args, **kwargs)
            token = conn.exec_driver_sql("SELECT token FROM analytics_revision WHERE id=1").scalar_one()
            key = (conn.engine, fn, token, args, tuple(sorted(kwargs.items())))
            with _lock:
                raw = _entries.get(key)
                if raw is not None:
                    _entries.move_to_end(key)
            if raw is not None:
                return json.loads(raw)
            result = fn(db, *args, **kwargs)
        raw = json.dumps(result, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode()
        if len(raw) <= MAX_ENTRY_BYTES:
            with _lock:
                _entries[key] = raw
                if len(_entries) > MAX_ENTRIES:
                    _entries.popitem(last=False)
        return result
    return wrapper
