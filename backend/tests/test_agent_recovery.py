"""本地脚本模型与独立数据库。外部故障不能让助手重放已完成的业务操作。"""
import json
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session

from app.agent.engine import AgentEngine
from app.core.config import settings as config
from app.models import (
    AgentMessage,
    AgentSession,
    OperationLog,
    Report,
    Suggestion,
    SuggestionEvent,
    ToolCallLog,
    User,
)
from tests.factories import catalog, database, sale


class ScriptedProvider:
    def __init__(self, *replies):
        self.replies = iter(replies)

    def chat(self, messages, tools):
        reply = next(self.replies, None)
        if reply is None:
            raise RuntimeError("模拟上游断流")
        return {"content": "", "tool_calls": reply}


def draft(arguments, call_id="1"):
    return {"id": call_id, "name": "create_suggestion", "arguments": arguments}


def assistant(db, provider=None):
    user = User(username="test", role="manager", password_hash="unused")
    db.add(user)
    db.flush()
    session = AgentSession(user_id=user.id, mode="llm" if provider else "rule")
    db.add(session)
    db.commit()
    return AgentEngine(db, session, user, [], provider)


@contextmanager
def assistant_db():
    with TemporaryDirectory() as tmp:
        engine = database(Path(tmp) / "assistant.db")
        try:
            with Session(engine, expire_on_commit=False) as db:
                yield db
        finally:
            engine.dispose()


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


@settings(max_examples=10, deadline=None)
@given(repeats=st.integers(1, 4), suffix=st.text(alphabet="甲乙丙丁", max_size=4))
def test_repeated_write_and_provider_failure_keep_one_draft_and_history(repeats, suffix):
    args = json.dumps({"type": "other", "title": "复盘" + suffix})
    with assistant_db() as db:
        provider = ScriptedProvider(*[[draft(args, str(i))] for i in range(repeats)])
        events = list(assistant(db, provider).stream("帮我创建建议"))
        assert events[-1]["type"] == "done" and events[-1]["mode"] == "rule"
        assert any(e["type"] == "fallback" for e in events)
        assert count(db, Suggestion) == count(db, OperationLog) == count(db, AgentMessage) == 1
        message = db.scalars(select(AgentMessage)).one()
        assert message.content == events[-2]["content"] and "工单 #1" in message.content
        logs = db.scalars(select(ToolCallLog)).all()
        assert len(logs) == repeats and {log.message_id for log in logs} == {message.id}
        assert sum(log.status == "ok" for log in logs) == 1


@settings(max_examples=8, deadline=None)
@given(has_catalog=st.booleans(), intent=st.sampled_from(["创建建议", "生成建议", "建个建议", "建建议"]))
def test_empty_catalog_cannot_create_unsubstantiated_draft(has_catalog, intent):
    with assistant_db() as db:
        if has_catalog:
            catalog(db)
        events = list(assistant(db).stream("帮我" + intent))
        assert count(db, Suggestion) == count(db, OperationLog) == 0
        assert "暂无经营数据" in events[-2]["content"]
        assert events[-1]["type"] == "done"


@settings(max_examples=5, deadline=None)
@given(days=st.integers(1, 30), qty=st.integers(1, 20))
def test_provider_failure_after_report_does_not_replay_weekly(days, qty):
    with assistant_db() as db:
        catalog(db)
        sale(db, date(2026, 11, 6), qty, 1)
        provider = ScriptedProvider([{"id": "report", "name": "generate_report",
                                      "arguments": json.dumps({"days": days})}])
        events = list(assistant(db, provider).stream("生成周报"))
        assert events[-1]["mode"] == "rule" and "报告 #1" in events[-2]["content"]
        assert count(db, Report) == count(db, ToolCallLog) == count(db, AgentMessage) == 1
        assert db.scalars(select(OperationLog.action)).all() == ["report.generate"]
        assert f"¥{qty * 2:.1f}" in db.scalar(select(Report.content_md))


@settings(max_examples=8, deadline=None)
@given(limit=st.integers(1, 5), excess=st.integers(1, 10))
def test_tool_budget_counts_individual_calls_even_in_one_reply(limit, excess):
    from unittest.mock import patch

    calls = [draft(json.dumps({"type": "other", "title": f"备餐{i}"}), str(i))
             for i in range(limit + excess)]
    with assistant_db() as db, patch.object(config, "agent_max_steps", limit):
        events = list(assistant(db, ScriptedProvider(calls)).stream("创建建议"))
        assert count(db, Suggestion) == count(db, ToolCallLog) == count(db, OperationLog) == limit
        assert sum(e["type"] == "tool_result" for e in events) == limit
        assert "上限" in events[-2]["content"] and events[-1]["type"] == "done"


@settings(max_examples=12, deadline=None)
@given(raw=st.sampled_from(["", "{", "[", "[]", "false", "null", "0", "NaN",
                           '{"days":3,"days":7}', '{"misspelt":true}', '{"days":1e999}', None]))
def test_invalid_provider_args_never_use_default_write_arguments(raw):
    with assistant_db() as db:
        provider = ScriptedProvider([{"id": "1", "name": "generate_report", "arguments": raw}])
        events = list(assistant(db, provider).stream("生成周报"))
        log = db.scalars(select(ToolCallLog)).one()
        assert log.status == "error" and "参数" in log.result_summary
        assert "暂无经营数据" not in str(events)
        json.dumps(events, allow_nan=False)


def draft_turn(db, accepted, remaining=1):
    calls = [draft(json.dumps({"type": "other", "title": f"建议{i}"}), str(i)) for i in range(accepted + remaining)]
    stream = assistant(db, ScriptedProvider(calls)).stream("创建建议")
    assert next(stream)["type"] == "mode"
    for _ in range(accepted):
        assert next(stream)["type"] == "tool_call"
        assert next(stream)["status"] == "ok"
    return stream


def assert_committed_drafts(stream_db, accepted):
    # 模拟流式请求退出。失败的子会话可能已经回滚底层事务，不重复回滚外层。
    engine = stream_db.get_bind()
    stream_db.close()
    engine.dispose()  # 从新连接读取磁盘上的结果。
    with Session(engine) as db:
        for model in (Suggestion, SuggestionEvent, OperationLog, ToolCallLog):
            assert count(db, model) == accepted
        assert db.scalars(select(Suggestion.title).order_by(Suggestion.id)).all() == [
            f"建议{i}" for i in range(accepted)]
        assert count(db, AgentMessage) == int(accepted > 0)
        if accepted:
            answer = db.scalar(select(AgentMessage.content))
            assert answer.count("已创建建议工单") == accepted and f"工单 #{accepted}（" in answer


@settings(max_examples=10, deadline=None)
@given(accepted=st.integers(0, 4), pending=st.booleans())
@example(accepted=1, pending=False)
def test_stream_close_after_success_preserves_audited_result(accepted, pending):
    with assistant_db() as db:
        stream = draft_turn(db, accepted)
        if pending:
            assert next(stream)["type"] == "tool_call"
        stream.close()
        assert_committed_drafts(db, accepted)


@settings(max_examples=12, deadline=None)
@given(change=st.sampled_from(["role", "password"]), accepted=st.integers(0, 3),
       remaining=st.integers(1, 3))
@example(change="role", accepted=0, remaining=1)
@example(change="password", accepted=1, remaining=2)
def test_revoked_turn_cannot_write_or_continue_after_wait(change, accepted, remaining):
    with assistant_db() as db:
        stream = draft_turn(db, accepted, remaining)
        assert next(stream)["type"] == "tool_call"
        with Session(db.get_bind()) as writer:
            values = {"role": "viewer"} if change == "role" else {"password_hash": "changed"}
            writer.execute(update(User).values(**values))
            writer.commit()
        result, terminal = list(stream)
        assert result["status"] == "error"
        assert terminal["type"] == "error" and "重新登录" in terminal["message"]
        assert count(db, Suggestion) == count(db, OperationLog) == accepted
        logs = db.scalars(select(ToolCallLog.status).order_by(ToolCallLog.id)).all()
        assert logs == ["ok"] * accepted + ["error"]
        assert "重新登录" in db.scalar(select(AgentMessage.content))


@settings(max_examples=20, deadline=None)
@given(accepted=st.integers(0, 3),
       table=st.sampled_from(["suggestion", "suggestion_event", "operation_log", "agent_message", "tool_call_log"]))
@example(accepted=0, table="tool_call_log")
@example(accepted=2, table="agent_message")
def test_audit_insert_failure_rolls_back_business_write(accepted, table):
    with assistant_db() as db:
        stream = draft_turn(db, accepted)
        assert next(stream)["type"] == "tool_call"

        @event.listens_for(db.get_bind(), "before_cursor_execute")
        def fail_write(_conn, _cursor, statement, *_):
            # 后续工具更新同一条可恢复答复，业务对象、事件与审计则逐条插入。
            if statement.startswith((f"INSERT INTO {table} ", f"UPDATE {table} ")):
                raise RuntimeError("模拟写入失败")

        with pytest.raises(RuntimeError, match="模拟写入失败"):
            next(stream)
        assert_committed_drafts(db, accepted)
