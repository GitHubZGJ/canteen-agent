"""应用启动与命令行导数共用的迁移入口。无版本标记时只接管已知的 SQLite 布局。"""
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from app.core.config import BACKEND_DIR
from app.core.database import begin_sqlite_write
from app.core.sales_rollup import DIRTY, rebuild_sales

INITIAL = "a0257ec18a4d"
DISH_POINTS = "5e6deec0363d"
REVISION_TOKEN = "b9c4a7615d02"
ACTUALS = "cc78b80e114e"
SALES = "dc720c4372b3"
UPDATE_GUARDS = "ef491b2d0768"
SESSION_VERSION = "f038a623ae14"
DATASET_ORIGIN = "fc52ea6a04d1"
DATASET_INTEGRITY = "42b33fce9270"
SESSION_REVOCATION = "73ea6d93421a"


def _config(connection):
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["connection"] = connection
    return cfg


def _signature(connection):
    """只接受已知业务约束和派生对象。忽略约束名、建列顺序及旧版菜品外键的可空性。"""
    inspector = inspect(connection)
    tables = {}
    for table in set(inspector.get_table_names()) - {"alembic_version"}:
        columns = {}
        for column in inspector.get_columns(table):
            name = column["name"]
            # 早期 5e6 库有两种可空性，后续 94f 统一为可空。
            nullable = column["nullable"] or (table, name) == ("forecast_result", "dish_id")
            columns[name] = (str(column["type"]), nullable, column["primary_key"], column["default"])
        # PRAGMA 的结果还包含 ON UPDATE / ON DELETE，忽略外键声明顺序。
        fks = {tuple(row[1:]) for row in connection.exec_driver_sql(
            'SELECT * FROM pragma_foreign_key_list(?)', (table,))}
        checks = {c["sqltext"] for c in inspector.get_check_constraints(table)}
        unique = {tuple(u["column_names"]) for u in inspector.get_unique_constraints(table)}
        tables[table] = (columns, fks, checks, unique)
    # 仅比较名称会漏掉被改写的缓存失效触发器、同名自定义视图及部分索引。
    objects = set(connection.exec_driver_sql(
        "SELECT type, name, sql FROM sqlite_master "
        "WHERE type IN ('index','view','trigger') AND sql IS NOT NULL"))
    return tables, objects


def _adopt_legacy(conn):
    inspector = inspect(conn)
    tables = set(inspector.get_table_names())
    if "alembic_version" in tables and conn.exec_driver_sql("SELECT version_num FROM alembic_version").first():
        return
    if not tables - {"alembic_version"}:
        return
    failure = "未标记版本的数据库与已知结构不一致。请备份并检查表结构及外键，未自动盖章或重建。"
    if "forecast_result" not in tables:
        raise RuntimeError(failure)
    columns = {c["name"] for c in inspector.get_columns("forecast_result")}
    revision = ACTUALS if "actual_qty" in columns else DISH_POINTS if "dish_id" in columns else INITIAL
    if revision == DISH_POINTS and "analytics_revision" in tables:
        revision = REVISION_TOKEN
    if DIRTY in tables:
        guards = conn.exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='sales_orders_update_replace'")
        revision = UPDATE_GUARDS if guards.first() else SALES
    if "user" in tables and any(c["name"] == "session_version" for c in inspector.get_columns("user")):
        revision = SESSION_VERSION
    if "dataset_origin" in tables:
        revision = DATASET_ORIGIN
    if "dataset_epoch" in tables:
        revision = DATASET_INTEGRITY
    if "revoked_session" in tables:
        revision = SESSION_REVOCATION
    # 参考库由冻结的迁移脚本生成，避免未来 ORM 改动改变识别规则。
    reference = create_engine("sqlite://")
    try:
        with reference.begin() as template:
            command.upgrade(_config(template), revision)
            if _signature(template) != _signature(conn):
                raise RuntimeError(failure)
    finally:
        reference.dispose()
    if conn.exec_driver_sql("PRAGMA foreign_key_check").first():
        raise RuntimeError(failure)
    if "analytics_revision" in tables:
        token = conn.exec_driver_sql("SELECT id, typeof(token), length(token) FROM analytics_revision").all()
        if token != [(1, "blob", 16)]:
            raise RuntimeError(failure)
    if revision in (UPDATE_GUARDS, SESSION_VERSION, DATASET_ORIGIN, DATASET_INTEGRITY, SESSION_REVOCATION):
        rebuild_sales(conn)
    command.stamp(_config(conn), revision)


def upgrade_database(engine):
    with engine.begin() as conn:
        if conn.dialect.name == "sqlite":
            # sqlite3 旧事务模式不会为 DDL 自动 BEGIN。显式事务让识别、盖章和迁移一起回滚。
            begin_sqlite_write(conn)
            _adopt_legacy(conn)
        command.upgrade(_config(conn), "head")
