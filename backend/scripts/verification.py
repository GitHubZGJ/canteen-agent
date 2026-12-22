"""验收脚本与接口测试共用的检查输出、演示账号登录及 SSE 解码。"""
import json


class Checks:
    def __init__(self):
        self.results = []

    def __call__(self, name: str, cond: bool, detail: str = "") -> None:
        self.results.append(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"（{detail}）" if detail else ""))

    def finish(self):
        failed = self.results.count(False)
        print(f"\n合计 {len(self.results)} 项，失败 {failed} 项")
        raise SystemExit(int(bool(failed)))


def login_headers(client, role="admin"):
    from app.services.seed import DEFAULT_USERS

    username, password, _ = next(u for u in DEFAULT_USERS if u[2] == role)
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    response.raise_for_status()
    return {"Authorization": "Bearer " + response.json()["data"]["token"]}


def parse_sse(text: str) -> list[dict]:
    return [json.loads(line.removeprefix("data: ")) for line in text.splitlines()
            if line.startswith("data: ")]


def live_metrics_succeeded(events: list[dict]) -> bool:
    """真实模型验收需要完整的指标调用、结果、答复和结束事件，降级不能算通过。"""
    if len(events) < 5 or events[0] != {"type": "mode", "mode": "llm"}:
        return False
    message, done = events[-2:]
    if (message.get("type") != "message" or not (message.get("content") or "").strip()
            or done.get("type") != "done" or done.get("mode") != "llm"
            or done.get("answer_source", "model") != "model"):
        return False
    tools = events[1:-2]
    if len(tools) % 2:
        return False
    calls = []
    for call, result in zip(tools[::2], tools[1::2], strict=True):
        if (call.get("type") != "tool_call" or result.get("type") != "tool_result"
                or call.get("tool") != result.get("tool") or result.get("status") != "ok"):
            return False
        calls.append(call.get("tool"))
    return "query_metrics" in calls


def verify_live_metrics(client):
    session = client.post("/api/agent/sessions", json={"mode": "auto", "title": "LLM 验收"})
    session.raise_for_status()
    sid = session.json()["data"]["id"]
    response = client.post(f"/api/agent/sessions/{sid}/messages",
                           json={"content": "看看最近 30 天的经营指标，用两句话总结"})
    response.raise_for_status()
    events = parse_sse(response.text)
    print("事件序列", [e["type"] for e in events])
    return live_metrics_succeeded(events)
