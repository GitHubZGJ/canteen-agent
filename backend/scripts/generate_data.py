"""从命令行生成演示库。默认只接受空库，明确指定 --reset 才能重建经营数据。"""
import argparse
import sys
from datetime import date
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.exceptions import BizException
from app.models import Canteen
from app.services.simulation import DEFAULT_END_DATE, generate, reset_business_data

# 兼容已有使用 scripts.generate_data 的程序和跨版本性能驱动。
__all__ = ["generate", "reset_business_data"]


def main() -> None:
    parser = argparse.ArgumentParser(description="生成食堂经营模拟数据")
    parser.add_argument("--days", type=int, default=180)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--end-date", type=date.fromisoformat, default=DEFAULT_END_DATE)
    parser.add_argument("--reset", action="store_true", help="清空已有经营数据后重建")
    args = parser.parse_args()

    from app.core.database import SessionLocal
    from app.main import run_migrations

    if not 1 <= args.days <= args.end_date.toordinal():
        parser.error("天数必须为正数，且开始日期不能早于 0001-01-01")
    run_migrations()

    with SessionLocal() as db:
        existing = db.query(Canteen).count()
        if existing and not args.reset:
            print("已存在经营数据；如需重建请加 --reset")
            sys.exit(1)
        started = perf_counter()

        def show_progress(day, count, total):
            print(f"  {day} 订单 {count}，累计 {total}，耗时 {perf_counter() - started:.1f}s", flush=True)

        try:
            counts = generate(db, days=args.days, seed=args.seed, end_date=args.end_date,
                              reset=args.reset, progress=show_progress)
        except BizException as exc:
            parser.error(exc.msg)
    print("生成完成：", counts)


if __name__ == "__main__":
    main()
