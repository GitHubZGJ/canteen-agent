"""经营周报：汇总指标、排行、预警与工单进展，生成 Markdown 留痕。"""
import re
from datetime import date
from html import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.analytics_cache import read_snapshot
from app.core.business_time import audit_time
from app.models import DatasetOrigin, Report, Suggestion
from app.services import analysis_service, dashboard_service
from app.services.common import data_max_date, log_operation, window_start
from app.services.dataset import generation
from app.services.suggestion_service import STATUS_LABELS


def _inline(value: str) -> str:
    """外部文本在网页预览及导出的 Markdown 中只占一行，不创建图片、标题或标签。"""
    text = escape(" ".join(value.splitlines()), quote=False)
    return re.sub(r"([\\[\]*_~|`])", r"\\\1", text)


def generate_weekly(db: Session, end: date | None = None, days: int = 7, *, user=None) -> dict:
    with read_snapshot(db):
        origin = db.scalar(select(DatasetOrigin.source).where(DatasetOrigin.id == 1))
        end = end or data_max_date(db)
        start = window_start(end, days)
        ov = dashboard_service.overview(db, start, end)
        rank = dashboard_service.ranking(db, start, end, "stall", 3)["items"]
        pf = analysis_service.portfolio(db, start, end)
        waste = analysis_service.waste(db, start, end)
        reviews = analysis_service.reviews(db, start, end)
        status_counts = dict(
            db.execute(select(Suggestion.status, func.count(Suggestion.id))
                       .where(Suggestion.dataset_generation == generation(db))
                       .group_by(Suggestion.status)).all()
        )
    k = {key: v["value"] for key, v in ov["kpis"].items()}
    slow = pf["slow_movers"][:3]
    alerts = waste["alerts"][:3]
    negative = reviews["negative_recent"][:3]
    satisfaction = k["satisfaction"] if k["satisfaction"] is not None else "-"
    lines = [
        f"# 食堂经营周报（{start} ～ {end}）",
        "",
        "## 核心指标",
        "",
        "| 指标 | 数值 |",
        "| --- | --- |",
        f"| 营收 | ¥{k['revenue']:,} |",
        f"| 订单数 | {k['orders']:,} |",
        f"| 客单价 | ¥{k['avg_value']} |",
        f"| 毛利率 | {k['gross_margin'] * 100:.1f}% |",
        f"| 浪费率 | {k['waste_rate'] * 100:.1f}% |",
        f"| 满意度 | {satisfaction} |",
        "",
        "## 档口营收前三",
        "",
        *[f"{i}. {_inline(r['name'])}：¥{r['revenue']:,}" for i, r in enumerate(rank, 1)],
        "",
        "## 预警",
        "",
        f"- 滞销菜品 {len(pf['slow_movers'])} 个"
        + (f"（{'、'.join(_inline(s['name']) for s in slow)} 等）" if slow else ""),
        f"- 浪费预警 {len(waste['alerts'])} 个菜品浪费率超 15%"
        + (f"（{'、'.join(_inline(a['name']) for a in alerts)} 等）" if alerts else ""),
        "",
        "## 工单进展",
        "",
        "、".join(f"{STATUS_LABELS.get(s, s)} {c} 个" for s, c in status_counts.items()) or "暂无工单",
        "",
        "## 负面评价摘录",
        "",
        *[f"- {_inline(n['dish_name'])}（{n['rating']} 分）：{_inline(n['content'])}" for n in negative],
        "",
        {"generated": "> 数据为模拟数据；指标口径见架构文档。",
         "csv": "> 当前经营库含 CSV 导入记录。请按导入批次核对来源和统计范围。"
         }.get(origin, "> 当前经营库的数据来源待确认。请在引用前核对原始记录。"),
    ]
    period = f"{start}~{end}"
    report = Report(type="weekly", period=period, content_md="\n".join(lines))
    db.add(report)
    if user is not None:
        db.flush()
        log_operation(db, user.id, "report.generate", f"report:{report.id}", period)
    db.commit()
    return {"id": report.id, "type": report.type, "period": period, "content_md": report.content_md,
            "created_at": audit_time(report.created_at)}


def list_reports(db: Session, limit: int = 20) -> list[dict]:
    rows = db.execute(select(Report).order_by(Report.id.desc()).limit(limit)).scalars().all()
    return [{"id": r.id, "type": r.type, "period": r.period,
             "created_at": audit_time(r.created_at)} for r in rows]


def get_report(db: Session, report_id: int) -> dict:
    from app.core.exceptions import BizException

    report = db.get(Report, report_id)
    if report is None:
        raise BizException(1002, "报告不存在", http_status=404)
    return {"id": report.id, "type": report.type, "period": report.period,
            "content_md": report.content_md, "created_at": audit_time(report.created_at)}
