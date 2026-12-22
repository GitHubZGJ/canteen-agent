"""用户意图是本轮写权限的上限。规则、模型和离线降级共用这个约束。"""
import json
from datetime import date, timedelta

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import select

from app.agent.intent import authorized_writes, query_window
from app.core.exceptions import BizException
from app.models import (
    ForecastRun,
    OperationLog,
    OptimizationRun,
    Report,
    Suggestion,
    ToolCallLog,
)
from tests.factories import catalog, sale
from tests.test_agent_recovery import (
    ScriptedProvider,
    assistant,
    assistant_db,
    count,
    draft,
)

LATEST = date(2025, 2, 25)
WRITES = (ForecastRun, OperationLog, OptimizationRun, Report, Suggestion)


def sample(db):
    catalog(db)
    for i in range(35):
        sale(db, LATEST - timedelta(days=i), 1, i + 1)


@settings(max_examples=30, deadline=None)
@given(action=st.sampled_from(["创建建议", "生成周报", "优化菜单", "发起菜品1的回测", "创建建议工单"]),
       template=st.sampled_from(["只看经营指标，不要{}。", "帮我解释{}的流程", "“{}”", "如何{}？",
                                 "请不要{}", "我不想{}！", "暂时不用{}，只查营收", "取消{}", "{}？"]))
@example(action="创建建议工单", template="只看经营指标，不要{}。")
@example(action="生成周报", template="查一下有哪些周报，不要{}。")
def test_no_writes_for_negation_inquiry_or_quotation(action, template):
    request = template.format(action)
    assert not authorized_writes(request)
    with assistant_db() as db:
        sample(db)
        events = list(assistant(db).stream(request))
        assert events[-1]["type"] == "done"
        assert all(count(db, model) == 0 for model in WRITES)
        if "指标" in request or "营收" in request:
            assert "营收" in events[-2]["content"]


@settings(max_examples=12, deadline=None)
@given(question=st.sampled_from(["只想看经营指标", "不要生成周报", "不要创建建议工单", "查看备餐预测"]),
       name=st.sampled_from(["create_suggestion", "optimize_menu", "generate_report", "forecast_demand"]))
@example(question="只想看经营指标", name="forecast_demand")
def test_provider_cannot_promote_a_read_request_to_write(question, name):
    call = draft(json.dumps({"title": "未要求的写入", "type": "other"}))
    if name != "create_suggestion":
        call.update(name=name, arguments='{"dish_id":1,"horizon":7}' if name == "forecast_demand" else "{}")
    with assistant_db() as db:
        sample(db)
        events = list(assistant(db, ScriptedProvider([call])).stream(question))
        assert any(e["type"] == "tool_result" and e["status"] == "error" for e in events)
        log = db.scalars(select(ToolCallLog)).one()
        assert log.status == "error" and "没有明确请求" in log.result_summary
        assert all(count(db, model) == 0 for model in WRITES)


@settings(max_examples=8, deadline=None)
@given(text=st.sampled_from(["创建建议", "帮我创建建议工单", "请生成周报", "不要生成周报，只查营业额",
                            "优化菜单", "只说创建建议的过程，不要创建建议", "最近7天营收"]))
def test_failed_model_falls_back_to_queries_only(text):
    with assistant_db() as db:
        sample(db)
        events = list(assistant(db, ScriptedProvider()).stream(text))
        assert any(e["type"] == "fallback" for e in events)
        assert events[-1]["mode"] == "rule"
        assert all(count(db, model) == 0 for model in WRITES)
        if "营业额" in text or "营收" in text:
            assert "营收" in events[-2]["content"]


@settings(max_examples=16, deadline=None)
@given(days=st.integers(1, 35), marker=st.sampled_from(["近", "过去", "最近"]),
       mode=st.sampled_from(["rule", "fallback"]))
@example(days=7, marker="最近", mode="rule")
@example(days=1, marker="近", mode="fallback")
@example(days=30, marker="最近", mode="rule")
def test_range_in_answer_and_saved_tool_args_match_request(days, marker, mode):
    with assistant_db() as db:
        sample(db)
        agent = assistant(db, ScriptedProvider() if mode == "fallback" else None)
        events = list(agent.stream(f"{marker} {days} 天的营业收入与订单数是多少？"))
        start = LATEST - timedelta(days=days - 1)
        expected = {"start": str(start), "end": str(LATEST)}
        calls = [e for e in events if e["type"] == "tool_call"]
        assert len(calls) == 1 and calls[0]["args"] == expected
        assert db.scalar(select(ToolCallLog.args_json)) == expected
        answer = events[-2]["content"]
        assert f"{start}～{LATEST}" in answer and f"订单 {days} 单" in answer and f"¥{days * 2}.0" in answer


@settings(max_examples=12, deadline=None)
@given(days=st.integers(1, 30), verb=st.sampled_from(["生成", "请生成", "帮我生成一份"]))
@example(days=7, verb="请生成")
def test_explicit_report_persists_one_requested_period(days, verb):
    with assistant_db() as db:
        sample(db)
        events = list(assistant(db).stream(f"{verb}最近 {days} 天的经营周报。"))
        assert events[-1]["type"] == "done"
        assert db.scalars(select(Report.period)).all() == [f"{LATEST - timedelta(days=days-1)}~{LATEST}"]
        assert db.scalars(select(OperationLog.action)).all() == ["report.generate"]


@settings(max_examples=25, deadline=None)
@given(first=st.dates(date(2000, 1, 1), date(2090, 1, 1)), days=st.integers(1, 365),
       connector=st.sampled_from([" 至 ", "到", "～", " - "]))
def test_explicit_date_boundaries_are_inclusive(first, days, connector):
    last = first + timedelta(days=days-1)
    assert query_window(None, f"营收 {first}{connector}{last}") == (first, last)
    assert query_window(None, f"{first:%Y年%m月%d日}订单") == (first, first)


@pytest.mark.parametrize(("term", "days"), [("最近七天", 7), ("过去两周", 14), ("近三十日", 30),
                                          ("最近１天", 1), ("过去一百零一天", 101)])
def test_chinese_time_terms(term, days):
    with assistant_db() as db:
        catalog(db)
        sale(db, LATEST, 1, 1)
        db.commit()
        assert query_window(db, term) == (LATEST - timedelta(days=days - 1), LATEST)


@settings(max_examples=14, deadline=None)
@given(term=st.sampled_from(["最近0天", "最近3661天", "2025-02-29", "2025-01-02到2024-12-31",
                            "最近七天和最近三天", "上个月", "2026年第一季度", "最近几天",
                            "2025-02-25 或 2025-02-03", "2025-02-25到2025-02-31"]))
@example(term="2025-02-01至2025-02")
@example(term="最近7天和上月")
@example(term="2025-02-25到")
def test_unknown_period_never_silently_uses_thirty_days(term):
    with pytest.raises(BizException):
        query_window(None, term + "的营收")
    with assistant_db() as db:
        sample(db)
        events = list(assistant(db).stream(term + "的营收"))
        assert not any(e["type"] == "tool_call" for e in events)
        assert "营收 ¥" not in events[-2]["content"] and events[-1]["type"] == "done"


@settings(max_examples=16, deadline=None)
@given(days=st.integers(1, 30), report=st.booleans(), omitted=st.booleans())
@example(days=7, report=True, omitted=False)
@example(days=7, report=False, omitted=True)
def test_model_cannot_replace_the_explicit_period(days, report, omitted):
    with assistant_db() as db:
        sample(db)
        start = LATEST - timedelta(days=days-1)
        fake = {"days": 30, "end": "2001-01-01"} if report else {"start": "2001-01-01"}
        call = {"id": "1", "name": "generate_report" if report else "query_metrics",
                "arguments": json.dumps({} if omitted else fake)}
        question = f"生成最近{days}天的经营周报" if report else f"最近{days}天有几单"
        events = list(assistant(db, ScriptedProvider([call])).stream(question))
        expected = {"days": days} if report else {"start": str(start)}
        expected["end"] = str(LATEST)
        assert [e["args"] for e in events if e["type"] == "tool_call"] == [expected]
        log = db.scalars(select(ToolCallLog)).one()
        assert log.status == "ok" and log.args_json == expected
        if report:
            assert db.scalars(select(Report.period)).all() == [f"{start}~{LATEST}"]
        else:
            assert f"订单 {days} 单" in events[-2]["content"]


@settings(max_examples=8, deadline=None)
@given(requested=st.one_of(st.none(), st.integers(2, 1000)))
@example(requested=None)
@example(requested=2)
def test_model_cannot_invent_or_substitute_a_forecast_dish(requested):
    with assistant_db() as db:
        sample(db)
        call = {"id": "1", "name": "forecast_demand", "arguments": '{"dish_id":1,"horizon":7}'}
        text = "发起回测" if requested is None else f"发起菜品{requested}的回测"
        events = list(assistant(db, ScriptedProvider([call])).stream(text))
        assert all(count(db, model) == 0 for model in WRITES)
        assert db.scalars(select(ToolCallLog)).one().status == "error"
        assert any(e["type"] == "tool_result" and e["status"] == "error" for e in events)


@settings(max_examples=6, deadline=None)
@given(prefix=st.sampled_from(["发起菜品", "运行菜品编号", "请做一次菜品 ID "]), model=st.booleans())
def test_named_forecast_runs_only_for_the_requested_dish(prefix, model):
    with assistant_db() as db:
        sample(db)
        sale(db, LATEST - timedelta(days=45), 1, 50)
        call = {"id": "1", "name": "forecast_demand", "arguments": '{"dish_id":1}'}
        agent = assistant(db, ScriptedProvider([call]) if model else None)
        events = list(agent.stream(prefix + "1 的回测"))
        assert db.scalars(select(ForecastRun.dish_id)).all() == [1]
        assert db.scalars(select(OperationLog.action)).all() == ["forecast.run"]
        assert "回测完成" in events[-2]["content"] and "None" not in events[-2]["content"]
