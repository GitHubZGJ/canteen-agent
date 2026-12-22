"""从含历史结果的首版数据库升级，保留可归属与不可归属的两类预测点。"""
from datetime import date
from unittest.mock import patch

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import Integer, create_engine, inspect, select, text
from sqlalchemy.orm import Session

from alembic import command
from app.core.analytics_cache import SOURCES
from app.core.config import BACKEND_DIR
from app.models import ForecastResult, ForecastRun
from app.services.forecast_service import get_run
from app.services.simulation import generate


@settings(max_examples=12, deadline=None)
@given(history=st.lists(st.tuples(st.sampled_from([None, 1, 2]), st.integers(0, 100)), max_size=9))
@example(history=[(1, 10), (None, 10)])
def test_upgrade_existing_forecast_history(history):
    engine = create_engine("sqlite://")
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    try:
        with patch("app.core.database.engine", engine):
            command.upgrade(cfg, "a0257ec18a4d")
            day = date(2026, 11, 6)
            with Session(engine) as db:
                generate(db, days=1, end_date=day)
                for run_id, (dish_id, qty) in enumerate(history, 1):
                    db.add(ForecastRun(id=run_id, dish_id=dish_id, target_start=day,
                                       target_end=day, model="historical"))
                    db.flush()
                    db.execute(text("INSERT INTO forecast_result "
                                    "(run_id,date,slot,predicted_qty,lower,upper) "
                                    "VALUES (:id,:day,'lunch',:qty,0,100)"),
                               {"id": run_id, "day": day.isoformat(), "qty": qty})
                db.commit()
            command.upgrade(cfg, "head")
        with Session(engine) as db:
            rows = db.scalars(select(ForecastResult).order_by(ForecastResult.id)).all()
            assert [(r.dish_id, r.predicted_qty) for r in rows] == history
            for i, (dish_id, qty) in enumerate(history, 1):
                detail = get_run(db, i)
                assert detail["unassigned_points"] == int(dish_id is None)
                if dish_id is None:
                    assert detail["series"] == []
                else:
                    series, = detail["series"]
                    assert detail["reconstructed_actual_points"] == 1
                    assert (series["dish_id"], series["points"][0]["predicted"]) == (dish_id, qty)
            triggers = db.execute(text("SELECT name FROM sqlite_master WHERE type='trigger'")).scalars()
            assert set(triggers) >= {f"analytics_{t}_{op}" for t in SOURCES for op in ("insert", "update", "delete")}
    finally:
        engine.dispose()


@settings(max_examples=6, deadline=None)
@given(quantity=st.integers(0, 1000))
def test_already_upgraded_not_null_layout_keeps_points(quantity):
    engine = create_engine("sqlite://")
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    try:
        with patch("app.core.database.engine", engine):
            command.upgrade(cfg, "5e6deec0363d")
            with engine.begin() as conn:
                ops = Operations(MigrationContext.configure(conn))
                with ops.batch_alter_table("forecast_result") as batch:
                    batch.alter_column("dish_id", existing_type=Integer(), nullable=False)
            with Session(engine) as db:
                generate(db, days=1)
                day = date(2026, 11, 6)
                run = ForecastRun(dish_id=1, target_start=day, target_end=day, model="历史")
                db.add(run)
                db.flush()
                db.execute(text("INSERT INTO forecast_result "
                                "(run_id,dish_id,date,slot,predicted_qty,lower,upper) "
                                "VALUES (:id,1,:day,'lunch',:qty,0,1000)"),
                           {"id": run.id, "day": day.isoformat(), "qty": quantity})
                db.commit()
            command.upgrade(cfg, "head")
        columns = {c["name"]: c for c in inspect(engine).get_columns("forecast_result")}
        assert columns["dish_id"]["nullable"]
        with Session(engine) as db:
            point = db.scalars(select(ForecastResult)).one()
            assert (point.dish_id, point.predicted_qty) == (1, quantity)
    finally:
        engine.dispose()


def test_cli_generation_on_fresh_database_can_then_start_app():
    import sys

    from sqlalchemy.orm import sessionmaker

    from app.main import run_migrations
    from scripts.generate_data import main

    engine = create_engine("sqlite://")
    try:
        with (patch("app.core.database.engine", engine),
              patch("app.core.database.SessionLocal", sessionmaker(engine)),
              patch.object(sys, "argv", ["generate_data.py", "--days", "1"])):
            main()
            run_migrations()
            with engine.connect() as conn:
                assert conn.execute(text("SELECT count(*) FROM alembic_version")).scalar_one() == 1
                assert conn.execute(text("SELECT count(*) FROM orders")).scalar_one() > 0
    finally:
        engine.dispose()
