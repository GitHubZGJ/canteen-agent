"""菜单优化服务：多目标打分 + 约束动作 + 运行留痕。"""
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.optimization import (
    DEFAULT_WEIGHTS,
    assign_actions,
    nutrition_score,
    score_dishes,
)
from app.core.analytics_cache import read_snapshot
from app.core.business_time import audit_time
from app.core.exceptions import ERR_PARAM, BizException
from app.models import Dish, OptimizationRun
from app.services.common import data_max_date, df_records, log_operation, window_start
from app.services.dataset import SourceVersion
from app.services.frames import dish_stats_frame


def run_optimization(db: Session, weights: dict | None, protected: list[int],
                     period_days: int, *, user=None) -> dict:
    with read_snapshot(db) as conn:
        version = SourceVersion.read(db)
        end = data_max_date(db)
        start = window_start(end, period_days)
        stats = dish_stats_frame(db, start, end)
        nut = pd.read_sql(select(Dish.id.label("dish_id"), Dish.nutrition_json), conn)
    nut["nutrition_score"] = nut["nutrition_json"].map(nutrition_score)
    stats = stats.merge(nut[["dish_id", "nutrition_score"]], on="dish_id", how="left")
    stats["nutrition_score"] = stats["nutrition_score"].fillna(0.5)
    try:
        scored = score_dishes(stats, weights)
    except ValueError as exc:
        raise BizException(ERR_PARAM, str(exc)) from exc
    acted = assign_actions(scored, protected)
    counts = {k: int(v) for k, v in acted["action"].value_counts().items()}
    cols = ["dish_id", "name", "stall_name", "score",
            "n_margin", "n_satisfaction", "n_nutrition", "n_waste", "action"]
    summary = {"dataset_generation": version.generation,
               "period": {"start": str(start), "end": str(end)}, "counts": counts,
               "protected": protected, "dishes": df_records(acted[cols])}
    run = OptimizationRun(
        scope="all",
        objectives_json={"margin": "毛利率", "satisfaction": "满意度",
                         "nutrition": "营养均衡", "waste": "低浪费"},
        weights_json=weights or DEFAULT_WEIGHTS,
        result_summary=summary,
    )
    version.lock_and_verify(db)
    db.add(run)
    if user is not None:
        db.flush()
        log_operation(db, user.id, "optimization.run", f"optimization_run:{run.id}")
    db.commit()
    return {"run_id": run.id, **summary}


def get_run(db: Session, run_id: int) -> dict:
    run = db.get(OptimizationRun, run_id)
    if run is None:
        raise BizException(1002, "优化运行不存在", http_status=404)
    return {"id": run.id, "run_id": run.id, "scope": run.scope, "objectives": run.objectives_json,
            "weights": run.weights_json, "created_at": audit_time(run.created_at),
            **run.result_summary}


def list_runs(db: Session, limit: int = 20) -> list[dict]:
    rows = db.execute(
        select(OptimizationRun).order_by(OptimizationRun.id.desc()).limit(limit)
    ).scalars().all()
    return [{"id": r.id, "scope": r.scope, "weights": r.weights_json,
             "counts": r.result_summary.get("counts", {}), "created_at": audit_time(r.created_at)}
            for r in rows]
