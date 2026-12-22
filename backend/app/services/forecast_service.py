"""备餐量预测服务：全历史回测、运行留痕、备餐节约测算。"""
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.analytics.forecast import (
    SEASONAL_PERIODS,
    error_metrics,
    holt_winters,
    is_sufficient,
    prediction_band,
    seasonal_naive,
)
from app.core.analytics_cache import cached_analysis, consistent_read, read_snapshot
from app.core.business_time import audit_time
from app.core.exceptions import ERR_PARAM, BizException
from app.models import (
    Canteen,
    Dish,
    ForecastResult,
    ForecastRun,
    Order,
    OrderItem,
    Stall,
    WasteRecord,
)
from app.services.common import (
    MAX_WINDOW_DAYS,
    MEAL_HOURS,
    check_span,
    datetime_range,
    log_operation,
)
from app.services.dataset import SourceVersion, generation
from app.services.sales import sales


def _daily_sales(db: Session, start: date, end: date, dish_ids) -> pd.DataFrame:
    """按菜品、餐段、日期在 SQL 层聚合，避免把订单明细传入 Python。"""
    f = sales(db, start, end).c
    stmt = (select(f.dish_id, f.slot, f.day, func.sum(f.quantity).label("quantity"))
            .where(f.dish_id.in_(dish_ids)).group_by(f.dish_id, f.slot, f.day))
    return pd.read_sql(stmt, db.connection(), parse_dates=["day"])


def _history_range(db: Session, dish_id: int | None, start: date | None, end: date | None) -> tuple[date, date]:
    if (start is None) != (end is None):
        raise BizException(ERR_PARAM, "请同时选择回测的开始和结束日期")
    stmt = select(func.min(Order.dining_time), func.max(Order.dining_time))
    if start is not None:
        check_span(start, end)
        stmt = stmt.where(*datetime_range(Order.dining_time, start, end))
    lo, hi = db.execute(stmt).one()
    if lo and (hi.date() - lo.date()).days >= MAX_WINDOW_DAYS and dish_id is not None:
        # 旧库中其他菜品的异常日期不应阻断本菜品的有效历史。
        lo, hi = db.execute(stmt.join(OrderItem, OrderItem.order_id == Order.id)
                            .where(OrderItem.dish_id == dish_id)).one()
    if lo is None:
        raise BizException(ERR_PARAM, "所选区间没有订单，请重新选择日期" if start else
                           "暂无经营数据，请先生成或导入数据")
    return lo.date(), hi.date()


def _aggregate(actuals: list, preds: list) -> dict:
    if not actuals:
        return {"mae": None, "mape": None}
    return error_metrics(np.concatenate(actuals), np.concatenate(preds))


@cached_analysis
def _calculate(db: Session, dish_id: int | None, horizon: int, safety_factor: float,
               start: date | None = None, end: date | None = None) -> dict:
    start, end = _history_range(db, dish_id, start, end)
    check_span(start, end)
    if (end - start).days + 1 < horizon + 28:
        raise BizException(ERR_PARAM, f"数据跨度不足，回测 {horizon} 天至少需要 {horizon + 28} 天，"
                                      f"当前订单跨度为 {(end - start).days + 1} 天")
    catalog = (select(Dish.id, Dish.stall_id, Dish.name, Stall.name, Canteen.id, Canteen.name)
               .select_from(Dish).join(Stall).join(Canteen))
    if dish_id is not None:
        stall_id = db.scalar(select(Dish.stall_id).where(Dish.id == dish_id))
        if stall_id is None:
            raise BizException(1002, "菜品不存在", http_status=404)
        catalog = catalog.where(Dish.stall_id == stall_id)
    rows = db.execute(catalog).all()
    dish_stall = {did: sid for did, sid, *_ in rows}
    identities = {str(did): {"dish_name": dish, "stall_id": sid, "stall_name": stall,
                             "canteen_id": cid, "canteen_name": canteen}
                  for did, sid, dish, stall, cid, canteen in rows if dish_id is None or did == dish_id}
    items = _daily_sales(db, start, end, [dish_id] if dish_id is not None else dish_stall.keys())
    by_series = {key: group.set_index("day")["quantity"]
                 for key, group in items.groupby(["dish_id", "slot"])}
    empty = pd.Series(dtype=float)
    all_dates = pd.date_range(start, end)
    train_end = end - timedelta(days=horizon)
    test_dates = pd.date_range(train_end + timedelta(days=1), end)
    train_ts = pd.Timestamp(train_end)
    train_days = (train_end - start).days + 1
    dish_ids = [dish_id] if dish_id is not None else sorted(dish_stall)
    stall_dish_count = pd.Series(dish_stall).value_counts().to_dict()
    stall_slot_daily = None

    result_rows, details = [], []
    chosen_a, chosen_p, naive_a, naive_p, hw_a, hw_p = [], [], [], [], [], []
    naive_sub_a, naive_sub_p = [], []  # 与 HW 同子集的基线，用于公平对比
    fallback_count = 0
    daily_forecast = dict.fromkeys(dish_ids, 0.0)

    for did in dish_ids:
        sid = dish_stall[did]
        for slot in MEAL_HOURS:
            series = by_series.get((did, slot), empty).reindex(all_dates, fill_value=0).astype(float)
            train = series.loc[:train_ts]
            actual = series.loc[test_dates].to_numpy()
            naive = seasonal_naive(train, horizon)
            if is_sufficient(train):
                try:
                    pred = holt_winters(train, horizon)
                    model = "holt_winters"
                except (ValueError, ArithmeticError, np.linalg.LinAlgError):
                    # 拟合失败（如数值不稳定）回退到同口径基线，并计数留痕
                    pred = naive.copy()
                    model = "seasonal_naive"
                    fallback_count += 1
            else:
                if stall_slot_daily is None:
                    history = (items[items["day"] <= train_ts] if dish_id is None else
                               _daily_sales(db, start, train_end, dish_stall.keys()))
                    stall_slot_daily = (history.assign(sid=history["dish_id"].map(dish_stall))
                                        .groupby(["sid", "slot"])["quantity"].sum() / train_days)
                mean = float(stall_slot_daily.get((sid, slot), 0.0)) / stall_dish_count.get(sid, 1)
                pred = np.full(horizon, mean)
                model = "stall_mean"
                fallback_count += 1
            # 同星期销量差反映训练期的历史波动，图上作为参考带展示。
            weekly_changes = train.diff(SEASONAL_PERIODS).dropna()
            lower, upper = prediction_band(pred, float(weekly_changes.std(ddof=0)))
            cm, nm = error_metrics(actual, pred), error_metrics(actual, naive)
            chosen_a.append(actual)
            chosen_p.append(pred)
            naive_a.append(actual)
            naive_p.append(naive)
            if model == "holt_winters":
                hw_a.append(actual)
                hw_p.append(pred)
                naive_sub_a.append(actual)
                naive_sub_p.append(naive)
            daily_forecast[did] += float(pred.mean())
            for i, d in enumerate(test_dates):
                result_rows.append({
                    "dish_id": did, "date": d.date().isoformat(), "slot": slot,
                    "predicted_qty": round(float(pred[i]), 1), "actual_qty": int(actual[i]),
                    "lower": round(float(lower[i]), 1), "upper": round(float(upper[i]), 1),
                })
            details.append({"dish_id": did, "slot": slot, "model": model,
                            "mae": cm["mae"], "mape": cm["mape"],
                            "naive_mae": nm["mae"], "naive_mape": nm["mape"]})

    chosen_m, naive_m, hw_m = _aggregate(chosen_a, chosen_p), _aggregate(naive_a, naive_p), _aggregate(hw_a, hw_p)
    naive_sub_m = _aggregate(naive_sub_a, naive_sub_p)

    # 备餐节约测算：按预测 × 安全系数备餐，对比历史平均浪费
    waste_hist = dict(db.execute(
        select(WasteRecord.dish_id, func.avg(WasteRecord.wasted_qty))
        .where(WasteRecord.date.between(start, train_end), WasteRecord.dish_id.in_(dish_ids))
        .group_by(WasteRecord.dish_id)
    ).all())
    total_saving, prep_rows = 0.0, []
    for did in dish_ids:
        demand = daily_forecast[did]
        suggested = float(np.ceil(demand * safety_factor))
        hist_wasted = float(waste_hist.get(did, 0.0))
        saving = max(0.0, hist_wasted - max(0.0, suggested - demand))
        total_saving += saving
        prep_rows.append({"dish_id": did, "avg_daily_forecast": round(demand, 1),
                          "suggested_prep": int(suggested), "hist_avg_wasted": round(hist_wasted, 1),
                          "estimated_saving": round(saving, 1)})

    params = {
        "horizon": horizon, "safety_factor": safety_factor, "training_end": train_end.isoformat(),
        "dish_count": len(dish_ids), "fallback_count": fallback_count,
        "catalog": identities, "training_start": start.isoformat(),
        "chosen": chosen_m, "seasonal_naive": naive_m, "holt_winters": hw_m,
        "seasonal_naive_same_subset": naive_sub_m,
        "holt_winters_pairs": len(hw_a),
        "total_estimated_saving": round(total_saving, 1),
        "prep_suggestions": prep_rows,
    }
    return {"start": test_dates[0].date().isoformat(), "end": end.isoformat(), "params": params,
            "points": result_rows, "details": details}


def run_forecast(db: Session, dish_id: int | None, horizon: int, safety_factor: float, *,
                 user=None, start: date | None = None, end: date | None = None) -> dict:
    with read_snapshot(db):
        version = SourceVersion.read(db)
        data = _calculate(db, dish_id, horizon, safety_factor, start, end)
    version.lock_and_verify(db)
    params = {**data["params"], "dataset_generation": version.generation}
    run = ForecastRun(dish_id=dish_id, target_start=date.fromisoformat(data["start"]),
                      target_end=date.fromisoformat(data["end"]), model="holt_winters",
                      mae=params["chosen"]["mae"], mape=params["chosen"]["mape"], params_json=params)
    db.add(run)
    db.flush()
    if data["points"]:
        db.execute(insert(ForecastResult), [
            {**p, "run_id": run.id, "date": date.fromisoformat(p["date"])} for p in data["points"]
        ])
    run_id = run.id
    if user is not None:
        log_operation(db, user.id, "forecast.run", f"forecast_run:{run_id}")
    db.commit()
    metrics = ("chosen", "seasonal_naive", "holt_winters", "seasonal_naive_same_subset", "holt_winters_pairs")
    return {"run_id": run_id, "metrics": {k: params[k] for k in metrics},
            "fallback_count": params["fallback_count"], "total_estimated_saving": params["total_estimated_saving"],
            "prep_suggestions": params["prep_suggestions"], "details": data["details"]}


@consistent_read
def get_run(db: Session, run_id: int) -> dict:
    run = db.get(ForecastRun, run_id)
    if run is None:
        raise BizException(1002, "预测运行不存在", http_status=404)
    catalog = run.params_json.get("catalog", {})
    names = {} if catalog else dict(db.execute(select(Dish.id, Dish.name)).all())
    archived = run.params_json.get("dataset_generation", 0) != generation(db)
    rows = db.execute(
        select(ForecastResult).where(ForecastResult.run_id == run_id)
        .order_by(ForecastResult.dish_id, ForecastResult.slot, ForecastResult.date)
    ).scalars().all()
    legacy = [r for r in rows if r.dish_id is not None and r.actual_qty is None]
    actual_map = {}
    if legacy and not archived:
        items = _daily_sales(db, run.target_start, run.target_end, {r.dish_id for r in legacy})
        actual_map = {(r.dish_id, r.slot, r.day.date()): r.quantity for r in items.itertuples()}
    groups: dict[tuple, dict] = {}
    unassigned = 0
    for r in rows:
        if r.dish_id is None:
            unassigned += 1
            continue
        key = (r.dish_id, r.slot)
        identity = catalog.get(str(r.dish_id), {"dish_name": names.get(r.dish_id, "")})
        g = groups.setdefault(key, {"dish_id": r.dish_id, **identity, "slot": r.slot, "points": []})
        g["points"].append({"date": str(r.date), "predicted": r.predicted_qty,
                            "lower": r.lower, "upper": r.upper,
                            "actual": r.actual_qty if r.actual_qty is not None else
                            None if archived else int(actual_map.get((r.dish_id, r.slot, r.date), 0))})
    return {"id": run.id, "dish_id": run.dish_id, "model": run.model,
            "mae": run.mae, "mape": run.mape, "params": run.params_json,
            "target_start": str(run.target_start), "target_end": str(run.target_end),
            "created_at": audit_time(run.created_at), "series": list(groups.values()),
            "unassigned_points": unassigned,
            "archived": archived,
            **({"missing_actual_points" if archived else "reconstructed_actual_points": len(legacy)}
               if legacy else {})}


def list_runs(db: Session, limit: int = 20) -> list[dict]:
    rows = db.execute(
        select(ForecastRun).order_by(ForecastRun.id.desc()).limit(limit)
    ).scalars().all()
    return [{"id": r.id, "dish_id": r.dish_id, "model": r.model, "mae": r.mae, "mape": r.mape,
             "target_start": str(r.target_start), "target_end": str(r.target_end),
             "created_at": audit_time(r.created_at)} for r in rows]
