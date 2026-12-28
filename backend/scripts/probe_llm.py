"""LLM 接入探测：验证 OpenAI 兼容端点与模型可用性（只读小调用，不打印密钥）。"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from app.core.config import model_endpoint, settings


def probe(model: str) -> bool:
    url = model_endpoint(settings.llm_base_url) + "/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "只回复两个字：正常"}],
        "max_tokens": 8,
    }
    try:
        # trust_env=False：本机代理环境变量有畸形值，国内端点直连即可
        with httpx.Client(trust_env=False, timeout=30) as client:
            resp = client.post(
                url,
                json=payload,
                headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            )
    except httpx.HTTPError as exc:
        print(f"[FAIL] {model} 网络错误：{type(exc).__name__}")
        return False
    if resp.status_code != 200:
        print(f"[FAIL] {model} HTTP {resp.status_code}")
        return False
    try:
        content = resp.json()["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError
    except (ValueError, IndexError, KeyError, TypeError):
        print(f"[FAIL] {model} 返回格式无效")
        return False
    print(f"[PASS] {model} 已收到非空文本")
    return True


if __name__ == "__main__":
    if not settings.llm_enabled:
        print("未配置 LLM，跳过探测（规则模式可用）")
        sys.exit(0)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--also", action="append", default=[], help="额外比较的模型，仅按明确指定调用")
    models = dict.fromkeys([settings.llm_model, *parser.parse_args().also])
    results = {model: probe(model) for model in models}
    sys.exit(0 if results[settings.llm_model] else 1)
