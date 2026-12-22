"""建议工单状态机与效果归因。

状态迁移：draft → approved / rejected；approved → in_progress；
in_progress → evaluating → closed（评估一次完成两步并落效果）。
"""
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.analytics_cache import consistent_read
from app.core.business_time import audit_time, business_now
from app.core.exceptions import ERR_PARAM, BizException
from app.models import (
    OptimizationRun,
    Suggestion,
    SuggestionEffect,
    SuggestionEvent,
    User,
)
from app.schemas.suggestions import check_content
from app.services import dashboard_service
from app.services.common import data_max_date, log_operation, window_start
from app.services.dataset import generation, lock_for_write, require_current

STATUS_LABELS = {"draft": "待审批", "approved": "已采纳", "rejected": "已驳回",
                 "in_progress": "执行中", "evaluating": "评估中", "closed": "已闭环"}
TRANSITIONS = {
    "approve": ("draft", "approved"),
    "reject": ("draft", "rejected"),
    "execute": ("approved", "in_progress"),
}
EFFECT_METRICS = ("revenue", "orders", "avg_value", "gross_margin", "waste_rate", "satisfaction")


def _get(db: Session, suggestion_id: int) -> Suggestion:
    suggestion = db.get(Suggestion, suggestion_id, populate_existing=True)
    if suggestion is None:
        raise BizException(1002, "建议工单不存在", http_status=404)
    return suggestion


def _event(db: Session, suggestion: Suggestion, from_status: str, to_status: str,
           operator: int, note: str = "") -> None:
    db.add(SuggestionEvent(suggestion_id=suggestion.id, from_status=from_status,
                           to_status=to_status, operator=operator, note=note))


def _username_map(db: Session) -> dict[int, str]:
    return dict(db.execute(select(User.id, User.username)).all())


def serialize(suggestion: Suggestion, names: dict[int, str], active: int) -> dict:
    try:
        content = check_content(suggestion.content_json)
    except ValueError:
        # 旧库可能保存过非有限数。单条坏记录不能阻断整页，也不应就地改写原始工单。
        content = {"note": "此历史工单内容格式无效，请联系管理员核对原始记录。"}
    return {
        "id": suggestion.id, "type": suggestion.type, "title": suggestion.title, "run_id": suggestion.run_id,
        "content": content, "status": suggestion.status,
        "archived": suggestion.dataset_generation != active,
        "status_label": STATUS_LABELS.get(suggestion.status, suggestion.status),
        "created_by": suggestion.created_by,
        "created_by_name": names.get(suggestion.created_by, ""),
        "reviewed_by": suggestion.reviewed_by,
        "reviewed_by_name": names.get(suggestion.reviewed_by, "") if suggestion.reviewed_by else "",
        "reviewed_at": str(suggestion.reviewed_at) if suggestion.reviewed_at else None,
        "executed_at": str(suggestion.executed_at) if suggestion.executed_at else None,
        "evaluate_after_days": suggestion.evaluate_after_days,
        "created_at": audit_time(suggestion.created_at),
    }


def create_suggestion(db: Session, user: User, type_: str, title: str,
                      content: dict | None, run_id: int | None = None) -> dict:
    lock_for_write(db)
    active = generation(db)
    if run_id is not None:
        run = db.get(OptimizationRun, run_id, populate_existing=True)
        if run is None:
            raise BizException(ERR_PARAM, "run_id 关联的优化运行不存在")
        require_current(run.result_summary.get("dataset_generation"), active)
    suggestion = Suggestion(type=type_, title=title, content_json=content or {},
                            created_by=user.id, run_id=run_id, dataset_generation=active)
    db.add(suggestion)
    db.flush()
    _event(db, suggestion, "new", "draft", user.id, "创建工单")
    log_operation(db, user.id, "suggestion.create", f"suggestion:{suggestion.id}", title)
    db.commit()
    return serialize(suggestion, _username_map(db), active)


@consistent_read
def list_suggestions(db: Session, status: str | None, page: int, page_size: int) -> dict:
    stmt = select(Suggestion).execution_options(populate_existing=True)
    if status:
        stmt = stmt.where(Suggestion.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(
        stmt.order_by(Suggestion.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    names = _username_map(db)
    active = generation(db)
    return {"total": total, "items": [serialize(s, names, active) for s in rows]}


@consistent_read
def detail(db: Session, suggestion_id: int) -> dict:
    suggestion = _get(db, suggestion_id)
    names = _username_map(db)
    events = db.execute(
        select(SuggestionEvent).where(SuggestionEvent.suggestion_id == suggestion_id)
        .order_by(SuggestionEvent.id)
    ).scalars().all()
    effects = db.execute(
        select(SuggestionEffect).where(SuggestionEffect.suggestion_id == suggestion_id)
        .order_by(SuggestionEffect.id)
    ).scalars().all()
    return {
        **serialize(suggestion, names, generation(db)),
        "events": [{"from": e.from_status, "to": e.to_status,
                    "from_label": "新建" if e.from_status == "new" else STATUS_LABELS.get(e.from_status, e.from_status),
                    "to_label": STATUS_LABELS.get(e.to_status, e.to_status),
                    "operator": e.operator, "operator_name": names.get(e.operator, ""),
                    "note": e.note, "created_at": audit_time(e.created_at)} for e in events],
        "effects": [{"metric": e.metric, "before": e.before_value,
                     "after": e.after_value, "delta": e.delta,
                     "evaluated_at": audit_time(e.evaluated_at)} for e in effects],
    }


def _transition(db: Session, sid: int, src: str, dst: str, label: str, **values) -> Suggestion:
    lock_for_write(db)
    active = generation(db)
    stmt = update(Suggestion).where(Suggestion.id == sid, Suggestion.status == src,
                                    Suggestion.dataset_generation == active)
    if dst == "evaluating":
        stmt = stmt.where(Suggestion.executed_at.is_not(None))
    updated = db.execute(stmt.values(status=dst, **values))
    if not updated.rowcount:
        suggestion = _get(db, sid)
        require_current(suggestion.dataset_generation, active)
        raise BizException(ERR_PARAM, f"状态不允许：当前{STATUS_LABELS[suggestion.status]}，无法{label}")
    return _get(db, sid)


def _apply_action(db, sid, user, action, label, note, **values):
    src, dst = TRANSITIONS[action]
    suggestion = _transition(db, sid, src, dst, label, **values)
    _event(db, suggestion, src, dst, user.id, note)
    log_operation(db, user.id, f"suggestion.{action}", f"suggestion:{sid}", note)
    db.commit()
    return detail(db, sid)


def review(db: Session, suggestion_id: int, user: User, approve: bool, note: str) -> dict:
    return _apply_action(db, suggestion_id, user, "approve" if approve else "reject",
                         "采纳" if approve else "驳回", note, reviewed_by=user.id, reviewed_at=business_now())


def execute(db: Session, suggestion_id: int, user: User, note: str) -> dict:
    return _apply_action(db, suggestion_id, user, "execute", "执行", note, executed_at=business_now())


def evaluate(db: Session, suggestion_id: int, user: User, note: str) -> dict:
    suggestion = _transition(db, suggestion_id, "in_progress", "evaluating", "评估")
    executed_day = suggestion.executed_at.date()
    last_data_day = data_max_date(db)
    # 数据可能滞后于执行时间：此时评估窗口锚定数据最新日期，并在复盘里注明
    lagged = executed_day > last_data_day
    if lagged:
        after_end = last_data_day
        after_start = window_start(after_end, suggestion.evaluate_after_days)
    else:
        span = min((last_data_day - executed_day).days + 1, suggestion.evaluate_after_days)
        after_end = executed_day + timedelta(days=span - 1)
        after_start = executed_day
    after_days = (after_end - after_start).days + 1
    before_start = window_start(after_start, after_days + 1)
    before_end = after_start - timedelta(days=1)

    _event(db, suggestion, "in_progress", "evaluating", user.id, "开始效果评估")
    before = dashboard_service.kpi_range(db, before_start, before_end)
    after = dashboard_service.kpi_range(db, after_start, after_end)
    saved = 0
    for metric in EFFECT_METRICS:
        b, a = before.get(metric), after.get(metric)
        if b is None or a is None:
            continue
        db.add(SuggestionEffect(suggestion_id=suggestion.id, metric=metric,
                                before_value=float(b), after_value=float(a),
                                delta=round(float(a) - float(b), 4)))
        saved += 1
    lag_note = f"数据滞后于执行时间，评估窗口锚定数据最新日期（{last_data_day}）。" if lagged else ""
    window_note = (f"评估窗口 {after_days} 天（{before_start}～{before_end} vs "
                   f"{after_start}～{after_end}），前后对比，非严格因果。{lag_note}{note}".strip())
    _event(db, suggestion, "evaluating", "closed", user.id, window_note)
    suggestion.status = "closed"
    log_operation(db, user.id, "suggestion.evaluate", f"suggestion:{suggestion.id}", window_note)
    db.commit()
    return {**detail(db, suggestion_id), "effect_count": saved, "window_days": after_days}
