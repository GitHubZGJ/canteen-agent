"""评价与营养纯函数。"""
import pandas as pd


def summarize_reviews(df: pd.DataFrame) -> dict:
    """输入需含 rating、sentiment、tags 列。"""
    if df.empty:
        return {"count": 0, "avg_rating": None, "rating_dist": {},
                "sentiment_dist": {}, "tag_counts": {}}
    tag_counts: dict[str, int] = {}
    for tags in df["tags"]:
        for tag in tags or []:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    return {
        "count": len(df),
        "avg_rating": round(float(df["rating"].mean()), 2),
        "rating_dist": {str(k): int(v) for k, v in df["rating"].value_counts().sort_index().items()},
        "sentiment_dist": {k: int(v) for k, v in df["sentiment"].value_counts().items()},
        "tag_counts": dict(sorted(tag_counts.items(), key=lambda x: -x[1])),
    }


def weighted_nutrition(df: pd.DataFrame) -> dict:
    """输入需含 quantity、calories、protein_g、fat_g、carbs_g 列（按销量加权）。"""
    result = {"sold_qty": int(df["quantity"].sum()) if len(df) else 0}
    for name in ("calories", "protein_g", "fat_g", "carbs_g"):
        if df.empty:
            result["avg_" + name] = None
            continue
        valid = df[df[name].notna()]
        sold = valid["quantity"].sum()
        result["avg_" + name] = round(float((valid[name] * valid["quantity"]).sum() / sold), 1) if sold else None
    return result
