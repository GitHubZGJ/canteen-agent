"""M4 验收验证：规则模式对话审计、工单闭环全流程、周报、权限、真实 LLM 冒烟。

退出码：0 全部通过；1 存在失败项。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from scripts.verification import Checks, login_headers, parse_sse, verify_live_metrics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="仅验证规则模式（默认）")
    mode.add_argument("--live-llm", action="store_true", help="额外请求已配置的真实模型")
    args = parser.parse_args()
    if args.live_llm and not settings.llm_enabled:
        parser.error("已要求真实模型验收，但缺少模型配置")
    check = Checks()
    with TestClient(app) as client:
        client.headers.update(login_headers(client))

        # ---- 规则模式对话：审计与回答 ----
        sid = client.post("/api/agent/sessions", json={"mode": "rule"}).json()["data"]["id"]
        events = parse_sse(client.post(f"/api/agent/sessions/{sid}/messages",
                                       json={"content": "看看最近的经营指标"}).text)
        types = [e["type"] for e in events]
        check("规则对话产生工具调用与答复",
              "tool_call" in types and "message" in types and "done" in types)
        message = next(e for e in events if e["type"] == "message")
        check("答复数字来自工具结果", "营收" in message["content"] and "¥" in message["content"])
        history = client.get(f"/api/agent/sessions/{sid}/messages").json()["data"]
        assistant = [m for m in history["messages"] if m["role"] == "assistant"][-1]
        check("工具调用已审计（含耗时与状态）",
              assistant["tool_calls"] and assistant["tool_calls"][0]["status"] == "ok"
              and assistant["tool_calls"][0]["latency_ms"] >= 0)

        # ---- 智能体创建建议 → 人工审批 → 执行 → 评估 → 闭环 ----
        events = parse_sse(client.post(f"/api/agent/sessions/{sid}/messages",
                                       json={"content": "帮我创建建议"}).text)
        result = next(e for e in events if e["type"] == "tool_result"
                      and e["tool"] == "create_suggestion")
        check("智能体仅创建草稿建议", result["status"] == "ok" and "suggestion_id" in result["summary"])
        suggestion_id = json.loads(result["summary"])["suggestion_id"]

        detail = client.post(f"/api/suggestions/{suggestion_id}/review",
                             json={"approve": True, "note": "采纳"}).json()["data"]
        check("人工审批后生效", detail["status"] == "approved")
        detail = client.post(f"/api/suggestions/{suggestion_id}/execute",
                             json={"note": "已执行"}).json()["data"]
        check("执行登记", detail["status"] == "in_progress" and detail["executed_at"])
        detail = client.post(f"/api/suggestions/{suggestion_id}/evaluate",
                             json={"note": "复盘"}).json()["data"]
        check("评估闭环且效果落库",
              detail["status"] == "closed" and detail["effect_count"] == 6,
              f"effect_count={detail['effect_count']}")
        check("状态迁移事件完整", len([e for e in detail["events"]]) == 5,
              f"{len(detail['events'])} 条事件")

        # ---- 周报 ----
        report = client.post("/api/reports/weekly", json={"days": 7}).json()["data"]
        check("周报生成且含核心指标",
              "核心指标" in report["content_md"] and "营收" in report["content_md"]
              and "工单进展" in report["content_md"])
        check("周报可检索", client.get(f"/api/reports/{report['id']}").json()["data"]["id"] == report["id"])

        # ---- 权限 ----
        viewer_headers = login_headers(client, "viewer")
        denied = client.post("/api/suggestions", json={"type": "other", "title": "越权测试"},
                             headers=viewer_headers)
        check("viewer 无法创建工单", denied.status_code == 403 and denied.json()["msg"] == "权限不足")
        foreign = client.get(f"/api/agent/sessions/{sid}/messages",
                             headers=viewer_headers)
        check("会话归属隔离", foreign.status_code == 403 and foreign.json()["msg"] == "无权访问该会话")

        if args.live_llm:
            check("大模型完成指标查询并生成答复", verify_live_metrics(client))
        else:
            print("[SKIP] 默认仅验证规则模式。配置模型并显式传入 --live-llm 才会请求外部服务。")

    check.finish()


if __name__ == "__main__":
    main()
