"""独立测试库与最小食堂样本，供跨模块属性和 SQL 对账复用。"""
from datetime import datetime, time

from sqlalchemy import create_engine

from app.core.database import Base, begin_sqlite_write
from app.models import Canteen, Dish, Order, OrderItem, Stall


def database(path):
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    # sqlite3 默认不会为 DDL 开启事务，避免每张表、索引和触发器各自落盘。
    with engine.begin() as conn:
        begin_sqlite_write(conn)
        Base.metadata.create_all(conn)
    return engine


def catalog(db):
    db.add(Canteen(id=1, name="测试食堂"))
    db.flush()
    db.add(Stall(id=1, canteen_id=1, name="测试档口", category="测试"))
    db.flush()
    db.add_all([Dish(id=i, stall_id=1, name=f"菜品{i}", category="测试", price=2, cost=1)
                for i in (1, 2)])
    db.flush()


def sale(db, day, qty, number, dish=1, hour=12):
    order = Order(order_no=str(number), canteen_id=1, stall_id=1, channel="dine_in",
                  dining_time=datetime.combine(day, time(hour)), amount=qty * 2)
    db.add(order)
    db.flush()
    db.add(OrderItem(order_id=order.id, dish_id=dish, quantity=qty, price=2, amount=qty * 2))
