"""在独立临时库中测量单菜品回测耗时。用法：python scripts/benchmark_forecast.py"""
import json
import sys
from datetime import date
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import Base
from app.models import OrderItem
from app.services.forecast_service import run_forecast
from app.services.simulation import generate


def main() -> None:
    with TemporaryDirectory() as tmp:
        engine = create_engine(f"sqlite:///{Path(tmp).as_posix()}/bench.db")
        try:
            Base.metadata.create_all(engine)
            with Session(engine) as db:
                generate(db, days=180, seed=42, end_date=date(2026, 11, 6))
                row_count = db.scalar(select(func.count()).select_from(OrderItem))
                run_forecast(db, dish_id=1, horizon=14, safety_factor=1.1)
                samples = []
                for _ in range(5):
                    start = perf_counter()
                    run_forecast(db, dish_id=1, horizon=14, safety_factor=1.1)
                    samples.append((perf_counter() - start) * 1000)
                print(json.dumps({"days": 180, "seed": 42, "dish_id": 1, "horizon": 14,
                                  "order_items": row_count, "median_ms": round(median(samples), 1),
                                  "samples_ms": [round(s, 1) for s in samples]}))
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
