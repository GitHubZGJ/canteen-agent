"""真实大模型智能体冒烟：一次 auto 会话对话，只输出事件类型和校验结果。

用法（backend 目录）：.venv/Scripts/python.exe scripts/smoke_llm_agent.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from scripts.verification import login_headers, verify_live_metrics


def main() -> None:
    if not settings.llm_enabled:
        print("未配置大模型，跳过（规则模式已由测试覆盖）")
        return
    with TestClient(app) as client:
        client.headers.update(login_headers(client))
        ok = verify_live_metrics(client)
        print("结果：", "PASS" if ok else "FAIL")
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
