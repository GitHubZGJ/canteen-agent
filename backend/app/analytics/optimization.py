"""菜单多目标优化纯函数：营养均衡打分、归一化加权、保底与档口下限约束。

打分 = w_margin·毛利 + w_satisfaction·满意度 + w_nutrition·营养 + w_waste·(1-浪费率)，
各目标先 min-max 归一到 [0,1]；权重自动归一，允许用户只调相对比例。
动作：得分前 20% 推广，底部 20% 中从最低分起汰换非保底菜品，受档口下限约束。
全程无随机，排序以 dish_id 决胜，结果完全可复现。
"""
import math

import pandas as pd

DEFAULT_WEIGHTS = {"margin": 0.4, "satisfaction": 0.3, "nutrition": 0.15, "waste": 0.15}
MIN_KEEP_PER_STALL = 10
ACTION_QUANTILE = 0.2


def nutrition_score(nutrition: dict) -> float:
    """热量适中（400～700 满分）、蛋白充足（≥25g 满分）、脂肪适中（≤25g 满分）。"""
    cal = float(nutrition.get("calories", 600))
    protein = float(nutrition.get("protein_g", 15))
    fat = float(nutrition.get("fat_g", 30))
    cal_s = 1.0 if 400 <= cal <= 700 else max(0.0, 1 - abs(cal - 550) / 550)
    protein_s = min(1.0, protein / 25)
    fat_s = 1.0 if fat <= 25 else max(0.0, 1 - (fat - 25) / 40)
    return round((cal_s + protein_s + fat_s) / 3, 4)


def _minmax(s: pd.Series) -> pd.Series:
    lo, hi = float(s.min()), float(s.max())
    if hi == lo:
        return pd.Series(0.5, index=s.index)
    return (s - lo) / (hi - lo)


def normalize_weights(weights: dict | None) -> dict:
    values = {**DEFAULT_WEIGHTS, **(weights or {})}
    if values.keys() != DEFAULT_WEIGHTS.keys() or any(
        not math.isfinite(v) or v < 0 for v in values.values()
    ):
        raise ValueError("权重必须是四项已知目标的非负有限数")
    scale = max(values.values())
    if not scale:
        raise ValueError("至少一项目标的权重必须大于零")
    scaled = {k: v / scale for k, v in values.items()}
    total = sum(scaled.values())
    return {k: v / total for k, v in scaled.items()}


def score_dishes(df: pd.DataFrame, weights: dict | None = None) -> pd.DataFrame:
    """输入需含 margin_rate、avg_rating、nutrition_score、waste_rate、dish_id、stall_id。"""
    w = normalize_weights(weights)
    out = df.copy()
    rating = out["avg_rating"]
    rating = rating.fillna(rating.dropna().median() if rating.notna().any() else 0.0)
    out["n_margin"] = _minmax(out["margin_rate"])
    out["n_satisfaction"] = _minmax(rating)
    out["n_nutrition"] = _minmax(out["nutrition_score"])
    out["n_waste"] = _minmax(1 - out["waste_rate"])
    out["score"] = (
        w["margin"] * out["n_margin"]
        + w["satisfaction"] * out["n_satisfaction"]
        + w["nutrition"] * out["n_nutrition"]
        + w["waste"] * out["n_waste"]
    ).round(4)
    return out


def assign_actions(scored: pd.DataFrame, protected: list[int] | None = None) -> pd.DataFrame:
    protected = set(protected or [])
    out = scored.sort_values(["score", "dish_id"], ascending=[False, True]).copy()
    count = max(1, int(len(out) * ACTION_QUANTILE))
    out["action"] = "保留"
    out.iloc[:count, out.columns.get_loc("action")] = "推广"
    # 从总排名末位起依次消耗各档口名额。保底菜不占名额，也不向底部 20% 之外扩张。
    quota = (out.groupby("stall_id").size() - MIN_KEEP_PER_STALL).clip(lower=0)
    bottom = out.tail(count).iloc[::-1]
    eligible = bottom[~bottom["dish_id"].isin(protected)]
    remove = eligible.groupby("stall_id").cumcount() < eligible["stall_id"].map(quota)
    out.loc[out["dish_id"].isin(eligible.loc[remove, "dish_id"]), "action"] = "汰换"
    return out
