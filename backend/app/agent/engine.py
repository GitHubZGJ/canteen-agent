"""智能体编排器：规则规划器 + 大模型「计划-执行」循环，事件流输出。

事件：mode / tool_call / tool_result / fallback / message / done。
每次工具调用写 tool_call_log；助手消息在流结束前落库并带上 message_id。
"""
import json
import time
from collections.abc import Iterator
from datetime import date

from sqlalchemy.orm import Session

from app.agent.intent import (
    RANGE_TOOLS,
    WRITE_HELP,
    authorized_writes,
    forecast_target,
    query_window,
)
from app.agent.providers import build_provider
from app.core.business_time import business_now
from app.core.config import settings
from app.core.deps import require_manager
from app.core.exceptions import ERR_FORBIDDEN, ERR_UNAUTHORIZED, BizException
from app.core.request_limits import MAX_JSON_BYTES, checked_json
from app.core.security import SessionProof
from app.models import AgentMessage, AgentSession, ToolCallLog, User
from app.services.auth_service import active_user
from app.tools import execute_tool, openai_tools, summarize_result

SYSTEM_PROMPT = """你是校园食堂经营分析助手，服务食堂经理。
规则：
1. 所有数字必须来自工具返回，严禁编造或估算。
2. 需要经营数据时先调用合适的工具；一次只回答用户当前的问题。
3. 你可以创建建议工单草稿（create_suggestion），但无权审批或执行；不得声称已生效。
4. 只有用户明确要求保存的操作才可写入。工具拒绝或失败时说明未保存，不得声称已经完成。
5. 用简洁中文回答，先给结论，再给关键依据。涉及日期时说明统计区间。
6. 今天是 {today}，数据最新日期由工具返回的 range 指明。"""

RULE_INTENTS = [
    (("指标", "营收", "营业额", "营业收入", "客流", "订单", "客单", "毛利", "生意", "经营情况"), "query_metrics"),
    (("四象限", "滞销", "组合", "abc", "ABC"), "analyze_portfolio"),
    (("预测", "备餐", "回测"), "forecast_demand"),
    (("评价", "满意", "口碑", "差评"), "analyze_reviews"),
    (("浪费", "损耗", "预警"), "detect_waste"),
]


def _parse_arguments(raw: object) -> dict | None:
    """只接受无重复键的有限 JSON 对象，解析失败不能等价于默认参数 {}。"""
    if not isinstance(raw, str) or len(raw) > MAX_JSON_BYTES:
        return None
    try:
        if len(raw.encode()) > MAX_JSON_BYTES:
            return None
        args = checked_json(raw)
    except (ValueError, RecursionError, OverflowError):
        return None
    return args if isinstance(args, dict) else None


class TurnAccessChanged(BizException):
    def __init__(self):
        super().__init__(ERR_UNAUTHORIZED, "登录状态或账号权限已变化，请重新登录后再试", http_status=401)


def current_actor(db: Session, identity: tuple[int, int, str], proof: SessionProof | None = None) -> User:
    """流可能在发起请求很久后才执行工具，必须按本轮开始时的身份重新核验。"""
    user_id, version, role = identity
    actor = active_user(db, user_id, proof)
    if actor is None or actor.session_version != version or actor.role != role:
        raise TurnAccessChanged()
    return actor


class AgentEngine:
    def __init__(self, db: Session, session: AgentSession, user: User,
                 history: list[dict], provider=None, *, proof: SessionProof | None = None):
        self.proof = proof
        self.db = db
        self.session = session
        self.user = user
        self.identity = (user.id, user.session_version, user.role)
        self.history = history
        self.provider = provider if provider is not None else build_provider()
        self.assistant: AgentMessage | None = None

        self.summaries: list[str] = []
        self.writes: set[tuple[str, str]] = set()
        self.allowed_writes: frozenset[str] = frozenset()
        self.forecast_dish_id: int | None = None
        self.window: tuple[date, date] | None = None

    def _save_answer(self, content: str) -> None:
        if self.assistant is None:
            self.assistant = AgentMessage(session_id=self.session.id, role="assistant", content=content)
            self.db.add(self.assistant)
        else:
            self.assistant.content = content
        self.db.flush()

    def _tool_events(self, name: str, args: dict | None) -> Iterator[dict]:
        # 将本轮明确的区间绑定到实际调用、SSE 和审计记录。解析失败的模型参数仍须被拒绝。
        if self.window and isinstance(args, dict):
            start, end = self.window
            if name in RANGE_TOOLS:
                args = {**args, "start": str(start), "end": str(end)}
            elif name == "generate_report":
                args = {**args, "days": (end - start).days + 1, "end": str(end)}
        yield {"type": "tool_call", "tool": name, "args": args or {}}
        started = time.perf_counter()
        revoked = False
        try:
            # 服务可以自行 commit，但只有外层会话能提交本次工具的业务、审计和回复。
            with Session(self.db.connection(), join_transaction_mode="rollback_only",
                         expire_on_commit=False) as tool_db:
                actor = current_actor(tool_db, self.identity, self.proof)
                result = execute_tool(tool_db, actor, name, args, seen_writes=self.writes,
                                      allowed_writes=self.allowed_writes, forecast_dish_id=self.forecast_dish_id)
                # 计算期间也可能改密或降权。完成写入后仍持有外层事务，拒绝时一起回滚。
                current_actor(tool_db, self.identity, self.proof)
            status = "ok"
        except BizException as exc:
            self.db.rollback()
            revoked = isinstance(exc, TurnAccessChanged)
            result = {"error": "当前角色无写操作权限" if exc.code == ERR_FORBIDDEN else exc.msg}
            status = "error"
        latency = int((time.perf_counter() - started) * 1000)
        self.summaries.append(self._compose(name, result))
        self._save_answer("\n".join(self.summaries))
        self.db.add(ToolCallLog(message_id=self.assistant.id, tool_name=name,
                                args_json=args or {}, result_summary=summarize_result(result),
                                status=status, latency_ms=latency))
        self.db.commit()
        yield {"type": "tool_result", "tool": name, "status": status, "latency_ms": latency,
               "summary": summarize_result(result, 300)}
        if revoked:
            raise TurnAccessChanged()
        return result

    def _finish(self, answer: str, mode: str, *, synthesized: bool = False) -> Iterator[dict]:
        if self.proof is not None:
            current_actor(self.db, self.identity, self.proof)
        if self.assistant is None or self.assistant.content != answer:
            self._save_answer(answer)
            self.db.commit()
        yield {"type": "message", "content": answer}
        yield {"type": "done", "message_id": self.assistant.id, "mode": mode,
               **({"answer_source": "local"} if synthesized else {})}

    def stream(self, text: str) -> Iterator[dict]:
        self.allowed_writes = authorized_writes(text)
        self.forecast_dish_id = forecast_target(text)
        mode = "llm" if self.session.mode == "llm" and self.provider is not None else "rule"
        yield {"type": "mode", "mode": mode}
        try:
            self.window = query_window(self.db, text)
        except BizException as exc:
            yield from self._finish(exc.msg, mode, synthesized=mode == "llm")
            return
        try:
            if mode == "llm":
                yield from self._llm_stream(text)
            else:
                yield from self._rule_stream(text)
        except TurnAccessChanged as exc:
            yield {"type": "error", "message": exc.msg}

    def _rule_plan(self, text: str) -> list[str]:
        if "create_suggestion" in self.allowed_writes:
            try:
                require_manager(self.user)
            except BizException:
                return ["create_suggestion"]  # 审计拒绝，跳过依赖的菜单优化。
            return ["optimize_menu", "create_suggestion"]
        if "forecast_demand" in self.allowed_writes:
            return ["forecast_demand"]
        if "generate_report" in self.allowed_writes:
            return ["generate_report"]
        if "optimize_menu" in self.allowed_writes:
            return ["optimize_menu"]
        plan = [name for keywords, name in RULE_INTENTS if any(k in text for k in keywords)]
        if plan:
            return plan[:3]
        if any(k in text for k in ("建议", "工单", "周报", "报告", "优化", "汰换", "推广", "菜单结构")):
            return []
        return ["query_metrics"]

    @staticmethod
    def _auto_suggestion_args(optimize_result: dict) -> dict:
        remove = optimize_result.get("remove_samples") or []
        dish = remove[0] if remove else None
        title = f"菜单调整建议：{dish['name']}" if dish else "菜单结构调整建议"
        return {"type": "menu_change", "title": title,
                "content": {"dish_id": dish["dish_id"] if dish else None,
                            "action": "汰换" if dish else "结构调整",
                            "reason": "多目标打分处于底部区间且满足档口下限约束" if dish else "请复核菜单优化结果",
                            "score": dish["score"] if dish else None},
                "run_id": optimize_result["run_id"]}

    def _rule_stream(self, text: str) -> Iterator[dict]:
        plan = self._rule_plan(text)
        if not plan:
            yield from self._finish(WRITE_HELP, "rule")
            return
        previous = None
        for name in plan:
            args = {}
            if name == "forecast_demand" and name in self.allowed_writes:
                args = {"dish_id": self.forecast_dish_id}
            elif name == "create_suggestion" and previous is not None:
                if "run_id" not in previous:
                    break
                args = self._auto_suggestion_args(previous)
            previous = yield from self._tool_events(name, args)
        yield from self._finish("\n".join(self.summaries), "rule")

    @staticmethod
    def _compose(name: str, result: dict) -> str:
        if "error" in result:
            return f"工具 {name} 执行失败：{result['error']}"
        if name == "query_metrics":
            k = result["kpis"]
            satisfaction = k["satisfaction"] if k["satisfaction"] is not None else "-"
            return (f"区间 {result['range']['start']}～{result['range']['end']}：营收 "
                    f"¥{k['revenue']:,}，订单 {k['orders']:,} 单，客单价 ¥{k['avg_value']}，"
                    f"毛利率 {k['gross_margin'] * 100:.1f}%，浪费率 "
                    f"{k['waste_rate'] * 100:.1f}%，满意度 {satisfaction}。")
        if name == "analyze_portfolio":
            q = result["quadrant_counts"]
            slow = "、".join(s["name"] for s in result["slow_movers"]) or "无"
            return (f"菜品组合：明星 {q.get('明星', 0)} 个、金牛 {q.get('金牛', 0)} 个、"
                    f"问题 {q.get('问题', 0)} 个、瘦狗 {q.get('瘦狗', 0)} 个；"
                    f"滞销预警示例：{slow}。")
        if name == "forecast_demand":
            if "latest_run" in result:
                r = result["latest_run"]
                return f"最近一次预测（运行 #{r['id']}）：MAE {r['mae']}，MAPE {r['mape']}。"
            if "hint" in result:
                return result["hint"]
            m = result["metrics"]
            if not m["holt_winters_pairs"]:
                return (f"回测完成（运行 #{result['run_id']}），已使用回退方法，"
                        "本次没有可比较的 Holt-Winters 序列。")
            return (f"回测完成（运行 #{result['run_id']}）：Holt-Winters MAE {m['holt_winters']['mae']}，"
                    f"同子集基线 MAE {m['seasonal_naive_same_subset']['mae']}；"
                    f"预计日节约 {result['total_estimated_saving']} 份备餐。")
        if name == "optimize_menu":
            samples = "、".join(d["name"] for d in result["remove_samples"]) or "无"
            return (f"菜单优化（运行 #{result['run_id']}）：推广 {result['counts'].get('推广', 0)}、"
                    f"保留 {result['counts'].get('保留', 0)}、汰换 {result['counts'].get('汰换', 0)}；"
                    f"建议汰换示例：{samples}。")
        if name == "analyze_reviews":
            s = result["sentiment_dist"]
            tags = "、".join(list(result["top_tags"])[:5]) or "无"
            return (f"评价 {result['count']} 条，均分 {result['avg_rating']}；"
                    f"正面 {s.get('pos', 0)}、中性 {s.get('neu', 0)}、负面 {s.get('neg', 0)}；"
                    f"高频标签：{tags}。")
        if name == "detect_waste":
            return (f"区间浪费率 {result['totals']['rate'] * 100:.1f}%，"
                    f"预警 {result['alert_count']} 个菜品。")
        if name == "create_suggestion":
            return (f"已创建建议工单 #{result['suggestion_id']}（{result['status_label']}），"
                    f"需经理在「建议工单」页审批后生效。")
        if name == "generate_report":
            return f"周报已生成（报告 #{result['report_id']}，区间 {result['period']}），可在报告中心查看。"
        return json.dumps(result, ensure_ascii=False)[:300]

    # ---- 大模型模式 ----
    def _llm_stream(self, text: str) -> Iterator[dict]:
        messages = [{"role": "system",
                     "content": SYSTEM_PROMPT.format(today=business_now().date().isoformat())}]
        messages += self.history
        messages.append({"role": "user", "content": text})
        tools = openai_tools()
        remaining = settings.agent_max_steps
        while remaining > 0:
            if self.proof is not None:
                current_actor(self.db, self.identity, self.proof)
                self.db.commit()  # 模型等待期间不占用连接
            try:
                reply = self.provider.chat(messages, tools)
                content = reply.get("content") or ""
                calls = reply.get("tool_calls") or []
                if not isinstance(content, str) or not isinstance(calls, list):
                    raise TypeError("模型响应格式错误")
                if any(not isinstance(tc, dict) or not isinstance(tc.get("name"), str)
                       or not isinstance(tc.get("id"), str) for tc in calls):
                    raise ValueError("模型工具调用格式错误")
            except Exception as exc:  # noqa: BLE001 - 仅外部模型错误降级，业务/审计异常交给上层处理。
                yield {"type": "fallback",
                       "reason": f"大模型调用失败（{exc.__class__.__name__}），已降级规则模式"}
                if self.summaries:
                    yield from self._finish("\n".join(self.summaries), "rule")
                else:
                    # 降级只能查询，避免将模型未完成的动作改由另一个规划器执行。
                    self.allowed_writes = frozenset()
                    yield from self._rule_stream(text)
                return
            if not calls:
                answer = content or "\n".join(self.summaries) or "（模型未返回内容，请换个问法。）"
                yield from self._finish(answer, "llm", synthesized=not content.strip())
                return
            messages.append({
                "role": "assistant", "content": content,
                "tool_calls": [{"id": tc["id"], "type": "function",
                                "function": {"name": tc["name"], "arguments": tc.get("arguments")}}
                               for tc in calls],
            })
            for tc in calls[:remaining]:
                args = _parse_arguments(tc.get("arguments"))
                result = yield from self._tool_events(tc["name"], args)
                remaining -= 1
                messages.append({"role": "tool", "tool_call_id": tc["id"],
                                 "content": summarize_result(result, 4000)})
        answer = "\n".join([*self.summaries, "已达到单轮工具调用上限，请缩小问题范围后再试。"])
        yield from self._finish(answer, "llm", synthesized=True)
