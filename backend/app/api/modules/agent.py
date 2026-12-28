"""智能体接口：会话管理、历史消息与 SSE 流式对话。"""
import json
import logging
from collections.abc import Iterator
from threading import Lock

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.engine import AgentEngine, TurnAccessChanged, current_actor
from app.core.analytics_cache import consistent_read
from app.core.business_time import audit_time
from app.core.config import settings
from app.core.database import SessionLocal, get_db
from app.core.deps import get_current_user
from app.core.exceptions import ERR_FORBIDDEN, ERR_PARAM, BizException
from app.core.response import ok
from app.models import AgentMessage, AgentSession, ToolCallLog, User
from app.schemas.agent import MessageIn, SessionCreate
from app.schemas.common import PathId
from app.services.common import log_operation

router = APIRouter(prefix="/api/agent", tags=["智能体"],
                   dependencies=[Depends(get_current_user)])
_busy = set()
_busy_lock = Lock()


def _own_session(db: Session, session_id: int, user: User) -> AgentSession:
    session = db.get(AgentSession, session_id)
    if session is None:
        raise BizException(1002, "会话不存在", http_status=404)
    if session.user_id != user.id:
        raise BizException(ERR_FORBIDDEN, "无权访问该会话", http_status=403)
    return session


def _reserve_turn(session_id: PathId, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)) -> Iterator[AgentSession]:
    """单进程内一个会话只处理一轮。请求退出（含断开）时释放，不跨模型等待持锁。"""
    session = _own_session(db, session_id, user)
    key = (db.get_bind(), session_id)
    with _busy_lock:
        if key in _busy:
            raise BizException(ERR_PARAM, "此会话仍在处理中，请等待上一条回复完成", http_status=409)
        _busy.add(key)
    try:
        yield session
    finally:
        with _busy_lock:
            _busy.discard(key)


@router.get("/sessions")
def list_sessions(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(
        select(AgentSession).where(AgentSession.user_id == user.id)
        .order_by(AgentSession.id.desc()).limit(30)
    ).scalars().all()
    return ok([{"id": s.id, "title": s.title, "mode": s.mode,
                "created_at": audit_time(s.created_at)} for s in rows])


@router.post("/sessions")
def create_session(body: SessionCreate, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    mode = "rule" if body.mode == "rule" else ("llm" if settings.llm_enabled else "rule")
    session = AgentSession(user_id=user.id, title=body.title, mode=mode)
    db.add(session)
    db.flush()
    log_operation(db, user.id, "agent.session.create", f"session:{session.id}", mode)
    db.commit()
    return ok({"id": session.id, "title": session.title, "mode": session.mode,
               "created_at": audit_time(session.created_at)})


@router.get("/sessions/{session_id}/messages")
def list_messages(session_id: PathId, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    return ok(_history(db, session_id, user))


@consistent_read
def _history(db, session_id, user):
    session = _own_session(db, session_id, user)
    rows = db.execute(
        select(AgentMessage).where(AgentMessage.session_id == session.id)
        .order_by(AgentMessage.id)
    ).scalars().all()
    logs = db.execute(
        select(ToolCallLog).join(AgentMessage, AgentMessage.id == ToolCallLog.message_id)
        .where(AgentMessage.session_id == session.id, AgentMessage.role == "assistant")
        .order_by(ToolCallLog.id)
    ).scalars()
    grouped: dict[int, list] = {}
    for log in logs:
        grouped.setdefault(log.message_id, []).append({
            "tool": log.tool_name, "args": log.args_json, "status": log.status,
            "latency_ms": log.latency_ms, "summary": log.result_summary,
        })
    return {"mode": session.mode, "title": session.title,
            "messages": [{"id": r.id, "role": r.role, "content": r.content,
                          "created_at": audit_time(r.created_at),
                          "tool_calls": grouped.get(r.id, [])} for r in rows]}


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/sessions/{session_id}/messages")
def send_message(session_id: PathId, body: MessageIn, request: Request,
                 db: Session = Depends(get_db), user: User = Depends(get_current_user),
                 session: AgentSession = Depends(_reserve_turn, scope="request")):
    history_rows = db.execute(
        select(AgentMessage).where(AgentMessage.session_id == session.id)
        .order_by(AgentMessage.id.desc()).limit(10)
    ).scalars().all()
    history = [{"role": r.role, "content": r.content}
               for r in reversed(history_rows) if r.content]
    db.add(AgentMessage(session_id=session.id, role="user", content=body.content))
    log_operation(db, user.id, "agent.message.send", f"session:{session.id}")
    identity = (user.id, user.session_version, user.role)
    proof = request.state.session_proof
    db.commit()
    # 测试可替换 app.state.session_factory，生产默认真实库
    session_factory = getattr(request.app.state, "session_factory", SessionLocal)

    def generator() -> Iterator[str]:
        with session_factory() as stream_db:
            try:
                stream_user = current_actor(stream_db, identity, proof)
                stream_session = _own_session(stream_db, session_id, stream_user)
                # 等待模型期间无需占用连接，生产会话配置 expire_on_commit=False。
                stream_db.commit()
                engine = AgentEngine(stream_db, stream_session, stream_user, history, proof=proof)
                for event in engine.stream(body.content):
                    yield _sse(event)
            except TurnAccessChanged as exc:
                yield _sse({"type": "error", "message": exc.msg})
            except Exception as exc:  # noqa: BLE001 - 流已开始，统一给出脱敏错误事件。
                logging.getLogger(__name__).error("对话处理失败 session_id=%s error=%s", session_id, type(exc).__name__)
                yield _sse({"type": "error", "message": "对话处理失败，请稍后重试。"})

    return StreamingResponse(generator(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})
