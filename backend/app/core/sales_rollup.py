"""SQLite 按日销售汇总。已写入的日子直接读汇总，变化的日子在同一快照内读原始订单。

V1 的日期、餐段与金额口径也是 Alembic 迁移的一部分。改口径需发布新迁移。
"""
from app.analytics.metrics import MEAL_HOURS

DAILY = "sales_by_dish"
HOURLY = "sales_by_hour"
DIRTY = "sales_dirty_day"
SCHEMAS = {
    DAILY: ("day TEXT, stall_id INTEGER, dish_id INTEGER, slot TEXT, quantity INTEGER, cents INTEGER, "
            "PRIMARY KEY(day, stall_id, dish_id, slot)"),
    HOURLY: "day TEXT, hour INTEGER, orders INTEGER, cents INTEGER, PRIMARY KEY(day, hour)",
}
HOUR = "CAST(substr(o.dining_time,12,2) AS INTEGER)"
SLOT = "CASE " + " ".join(
    f"WHEN {HOUR} BETWEEN {lo} AND {hi - 1} THEN '{name}'"
    for name, (lo, hi) in MEAL_HOURS.items()
) + " ELSE 'other' END"
CENTS = "sum(CAST(round(coalesce(i.amount,0)*100) AS INTEGER))"
REPLACED_ROWS = {
    "orders": "FROM orders WHERE id=NEW.id OR order_no=NEW.order_no",
    "order_item": "FROM order_item i JOIN orders o ON o.id=i.order_id WHERE i.id=NEW.id",
}


def _live(name):
    # 固定小表在外层，直接使用订单时间索引。日期为 SQLite ISO 文本，兼容最后一天 9999-12-31。
    source = (f" FROM {DIRTY} AS d CROSS JOIN orders AS o "
              "ON o.dining_time >= d.day AND o.dining_time < d.day || 'Z' ")
    if name == DAILY:
        # 固定先定位变化日的订单，再找明细，避免菜品筛选使 SQLite 改扫全历史。
        return (f"SELECT d.day, o.stall_id, i.dish_id, {SLOT}, sum(i.quantity), {CENTS}"
                f"{source}CROSS JOIN order_item AS i INDEXED BY ix_order_item_order_id "
                "ON i.order_id=o.id GROUP BY 1,2,3,4")
    return (f"SELECT d.day, {HOUR}, count(DISTINCT o.id), {CENTS}"
            f"{source}LEFT JOIN order_item AS i ON i.order_id=o.id GROUP BY 1,2")


def _triggers():
    for table in ("orders", "order_item"):
        for action in ("insert", "update", "delete"):
            rows = ("OLD", "NEW") if action == "update" else ("NEW" if action == "insert" else "OLD",)
            body = []
            for row in rows:
                if table == "orders":
                    source = f"SELECT substr({row}.dining_time,1,10)"
                else:
                    source = f"SELECT substr(dining_time,1,10) FROM orders WHERE id={row}.order_id"
                body.append(f"INSERT OR IGNORE INTO {DIRTY} {source};")
            yield f"sales_{table}_{action}", f"AFTER {action} ON {table} BEGIN {' '.join(body)} END"
        # SQLite 的 REPLACE 在默认设置下不触发隐式 DELETE 的触发器，覆盖前也要标记旧日期。
        previous = REPLACED_ROWS[table]
        yield f"sales_{table}_replace", (f"BEFORE INSERT ON {table} BEGIN INSERT OR IGNORE INTO {DIRTY} "
                                         f"SELECT substr(dining_time,1,10) {previous}; END")


def refresh_sales(conn):
    """仅在已有写事务中刷新。旧迁移步骤和其他数据库无此投影。"""
    if conn.dialect.name != "sqlite" or not conn.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (DIRTY,)
    ).first():
        return
    for name in SCHEMAS:
        conn.exec_driver_sql(f"DELETE FROM {name}_snapshot WHERE day IN (SELECT day FROM {DIRTY})")
        conn.exec_driver_sql(f"INSERT INTO {name}_snapshot {_live(name)}")
    conn.exec_driver_sql(f"DELETE FROM {DIRTY}")


def install_sales_v1(conn):
    if conn.dialect.name != "sqlite":
        return
    if conn.exec_driver_sql("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (DIRTY,)).first():
        return
    conn.exec_driver_sql(f"CREATE TABLE {DIRTY} (day TEXT PRIMARY KEY) WITHOUT ROWID")
    for name, schema in SCHEMAS.items():
        conn.exec_driver_sql(f"CREATE TABLE {name}_snapshot ({schema}) WITHOUT ROWID")
        conn.exec_driver_sql(f"CREATE VIEW {name} AS SELECT * FROM {name}_snapshot "
                             f"WHERE day NOT IN (SELECT day FROM {DIRTY}) UNION ALL {_live(name)}")
    conn.exec_driver_sql(f"CREATE INDEX ix_sales_dish_day ON {DAILY}_snapshot(dish_id, day)")
    for name, definition in _triggers():
        conn.exec_driver_sql(f"CREATE TRIGGER {name} {definition}")
    conn.exec_driver_sql(f"INSERT INTO {DIRTY} SELECT DISTINCT substr(dining_time,1,10) FROM orders")
    refresh_sales(conn)


def uninstall_sales_v1(conn):
    if conn.dialect.name != "sqlite":
        return
    for name, _ in _triggers():
        conn.exec_driver_sql(f"DROP TRIGGER IF EXISTS {name}")
    for name in SCHEMAS:
        conn.exec_driver_sql(f"DROP VIEW IF EXISTS {name}")
        conn.exec_driver_sql(f"DROP TABLE IF EXISTS {name}_snapshot")
    conn.exec_driver_sql(f"DROP TABLE IF EXISTS {DIRTY}")


def rebuild_sales(conn):
    """接管旧库或修复失效逻辑时，原位重建投影并通知其他连接。"""
    for name in SCHEMAS:
        conn.exec_driver_sql(f"DELETE FROM {name}_snapshot")
    conn.exec_driver_sql(f"DELETE FROM {DIRTY}")
    conn.exec_driver_sql(f"INSERT INTO {DIRTY} SELECT DISTINCT substr(dining_time,1,10) FROM orders")
    refresh_sales(conn)
    conn.exec_driver_sql("UPDATE analytics_revision SET token=randomblob(16) WHERE id=1")


def install_update_guards_v2(conn):
    """UPDATE OR REPLACE 还会隐式删除冲突行，其日期可能与 OLD、NEW 都不同。"""
    if conn.dialect.name != "sqlite":
        return
    for table, previous in REPLACED_ROWS.items():
        changed = "NEW.id != OLD.id" + (" OR NEW.order_no != OLD.order_no" if table == "orders" else "")
        conn.exec_driver_sql(
            f"CREATE TRIGGER IF NOT EXISTS sales_{table}_update_replace BEFORE UPDATE ON {table} "
            f"WHEN {changed} BEGIN INSERT OR IGNORE INTO {DIRTY} "
            f"SELECT substr(dining_time,1,10) {previous}; END")


def uninstall_update_guards_v2(conn):
    if conn.dialect.name == "sqlite":
        for table in REPLACED_ROWS:
            conn.exec_driver_sql(f"DROP TRIGGER IF EXISTS sales_{table}_update_replace")
