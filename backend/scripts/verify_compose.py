"""隔离验收 Compose。使用随机项目名、回环端口和临时卷，不读取项目 .env。"""
import argparse
import json
import os
import re
import secrets
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

ROOT = Path(__file__).resolve().parents[2]


def check_response(response):
    response.raise_for_status()
    body = response.json()
    assert body["code"] == 0, body.get("msg")
    return body["data"]


def verify(client, assets):
    assert check_response(client.get("/api/health")) == {"status": "ok"}
    spa = client.get("/agent")
    assert spa.status_code == 200 and 'id="app"' in spa.text
    verify_static_assets(client, spa.text, assets)
    web = {"X-Canteen-Client": "web", "Origin": str(client.base_url).rstrip("/")}
    login = client.post("/api/auth/login", headers=web, json={"username": "admin", "password": "Admin@123"})
    identity = check_response(login)
    assert "token" not in identity and "httponly" in login.headers["set-cookie"].lower()
    assert check_response(client.get("/api/auth/me", headers=web))["context"] == identity["context"]
    session = {**web, "X-Canteen-Context": identity["context"]}
    assert client.get("/api/agent/sessions", headers=session).status_code == 200
    original = httpx.Cookies(client.cookies)
    assert original.get("canteen_session")
    assert client.post("/api/auth/logout", headers=session).status_code == 200
    assert client.get("/api/auth/me", headers=web).status_code == 401
    print("[PASS] 反向代理保留同源端口，浏览器 Cookie 登录、身份恢复与退出生效", flush=True)
    user = check_response(client.post("/api/auth/login", json={"username": "admin", "password": "Admin@123"}))
    client.headers.update({"Authorization": "Bearer " + user["token"]})
    role = check_response(client.get("/api/auth/me"))
    assert role["role"] == "admin"
    print("[PASS] SPA 路由、Nginx 代理、健康检查与登录", flush=True)
    result = check_response(client.post("/api/data/generate", json={
        "days": 45, "seed": 42, "end_date": "2026-11-06",
    }))
    summary = check_response(client.get("/api/dashboard/summary"))
    assert result["dish"] == 120 and summary["overview"]["kpis"]["orders"]["value"] > 0
    print(f"[PASS] 新卷生成 {result['orders']} 单并加载经营看板", flush=True)
    # 一千余条脱敏样本，兼顾 Nginx 请求体限制与应用行数、单字段限制。
    raw = "stall_name,dish_name,rating,content,created_at\n" + (
        "川湘风味,宫保鸡丁,4," + "模拟" * 200 + ",2026-11-05\n") * 1000
    assert 1024**2 < len(raw.encode()) < 5 * 1024**2
    imported = check_response(client.post("/api/data/import", data={"kind": "reviews"},
                                          files={"file": ("reviews.csv", raw.encode(), "text/csv")}))
    assert imported["imported"] == 1000 and imported["error_count"] == 0
    retried = check_response(client.post("/api/data/import", data={"kind": "reviews"},
                                         files={"file": ("reviews.csv", raw.encode(), "text/csv")}))
    assert retried["imported"] == 0 and retried["error_count"] == 1000
    print("[PASS] 同文件 1,000 条相同评价全部保留，整批重试没有新增评分", flush=True)
    too_big = client.post("/api/data/import", data={"kind": "reviews"},
                          files={"file": ("big.csv", b"x" * (5 * 1024**2 + 1), "text/csv")})
    assert too_big.status_code == 400 and too_big.json()["code"] == 1001
    print("[PASS] 超过 1 MiB 的 CSV 成功导入，5 MiB 加 1 字节由应用拒绝", flush=True)
    run = check_response(client.post("/api/forecast/runs", json={"dish_id": 1, "horizon": 14}))
    detail = check_response(client.get(f"/api/forecast/runs/{run['run_id']}"))
    assert len(detail["series"]) == 3 and "reconstructed_actual_points" not in detail
    session = check_response(client.post("/api/agent/sessions", json={"mode": "auto"}))
    assert session["mode"] == "rule"
    endpoint = f"/api/agent/sessions/{session['id']}/messages"
    with client.stream("POST", endpoint, json={"content": "帮我创建建议"}) as response:
        response.raise_for_status()
        assert response.headers["content-type"].startswith("text/event-stream")
        events = [json.loads(line[5:]) for line in response.iter_lines() if line.startswith("data:")]
    assert events[-1]["type"] == "done"
    calls = check_response(client.get(endpoint))["messages"][-1]["tool_calls"]
    assert [(c["tool"], c["status"]) for c in calls] == [("optimize_menu", "ok"), ("create_suggestion", "ok")]
    ticket, = check_response(client.get("/api/suggestions"))["items"]
    assert ticket["status"] == "draft"
    report = check_response(client.post("/api/reports/weekly", json={"days": 7}))
    assert "核心指标" in report["content_md"] and "含 CSV 导入记录" in report["content_md"]
    print("[PASS] 回测、规则 SSE、两条工具审计、唯一草稿、周报", flush=True)
    rebuilt = check_response(client.post("/api/data/generate", json={
        "days": 30, "seed": 22, "end_date": "2026-11-06", "reset": True,
    }))
    assert rebuilt["orders"] != result["orders"]
    refreshed = check_response(client.get("/api/dashboard/summary"))
    assert refreshed["overview"]["kpis"]["orders"]["value"] == rebuilt["orders"]
    assert not detail["archived"]
    assert check_response(client.get(f"/api/forecast/runs/{run['run_id']}")) == {**detail, "archived": True}
    ticket_url = f"/api/suggestions/{ticket['id']}"
    assert check_response(client.get(ticket_url))["archived"]
    assert client.post(ticket_url + "/review", json={"approve": True}).status_code == 409
    assert check_response(client.get(f"/api/reports/{report['id']}")) == report
    latest = check_response(client.post("/api/reports/weekly", json={"days": 7}))
    assert "数据为模拟数据" in latest["content_md"] and "暂无工单" in latest["content_md"]
    print("[PASS] 重建后旧工单只读、不能采纳，当前周报不计入旧工单", flush=True)
    print("[PASS] 带回测历史重建后看板与新来源更新，原回测详情和归档周报保持不变", flush=True)
    return report, original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prebuilt", action="store_true", help="使用本机 canteen-audit-{backend,frontend}:check 镜像")
    args = parser.parse_args()
    project = "canteen-check-" + secrets.token_hex(6)
    env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
    env.pop("CANTEEN_BIND_HOST", None)
    env.update(JWT_SECRET=secrets.token_urlsafe(48), JWT_EXPIRE_HOURS="24",
               SEED_DEMO_USERS="true", BUSINESS_TIMEZONE="Asia/Shanghai",
               LLM_API_KEY="", LLM_BASE_URL="", LLM_MODEL="", AGENT_MAX_STEPS="8")
    with TemporaryDirectory(prefix=project) as tmp:
        empty = Path(tmp) / "empty.env"
        empty.touch()
        override = Path(tmp) / "isolated.yml"
        services = ["services:"]
        for name, port in [("backend", 8000), ("frontend", 80)]:
            services.extend([f"  {name}:", "    ports: !override", f'      - "127.0.0.1::{port}"'])
            if args.prebuilt:
                services.append(f"    image: canteen-audit-{name}:check")
        override.write_text("\n".join(services) + "\n", encoding="utf-8")
        command = ["docker", "compose", "--project-name", project, "--env-file", str(empty),
                   "-f", str(ROOT / "docker-compose.yml"), "-f", str(override)]

        def compose(*parts, capture=False):
            process = subprocess.run([*command, *parts], env=env, cwd=ROOT, check=True,
                                     stdout=subprocess.PIPE if capture else None, timeout=1200)
            if capture:
                return process.stdout.decode("utf-8").strip()

        base_config = json.loads(subprocess.check_output(
            [*command[:-2], "config", "--format", "json"], env=env, cwd=ROOT, timeout=30))
        for svc in base_config["services"].values():
            assert svc["ports"] and all(p["host_ip"] == "127.0.0.1" for p in svc["ports"])
        config = json.loads(compose("config", "--format", "json", capture=True))
        volume = config["volumes"]["canteen-data"]
        assert config["name"] == project and volume["name"].startswith(project) and not volume.get("external")
        for svc in config["services"].values():
            assert "container_name" not in svc
            assert all(p["host_ip"] == "127.0.0.1" and not p.get("published") for p in svc["ports"])
            assert all(v["type"] == "volume" and v["source"] == "canteen-data" for v in svc.get("volumes", []))
        assert not config["services"]["backend"]["environment"]["LLM_API_KEY"]
        print("[PASS] 默认端口仅绑定回环地址，验收使用随机项目、临时卷、临时端口和离线配置", flush=True)
        try:
            compose("up", "--no-build" if args.prebuilt else "--build", "-d", "--wait", "--wait-timeout", "120")
            compose("exec", "-T", "frontend", "nginx", "-t")
            base = "http://" + compose("port", "frontend", "80", capture=True)
            with httpx.Client(base_url=base, trust_env=False, timeout=180) as client:
                names = compose("exec", "-T", "frontend", "find", "/usr/share/nginx/html/assets",
                                "-type", "f", capture=True).splitlines()
                assets = {p.removeprefix("/usr/share/nginx/html") for p in names if p.endswith((".js", ".css"))}
                archived, revoked = verify(client, assets)
                compose("restart", "backend")
                for _ in range(60):
                    try:
                        if client.get("/api/health", timeout=3).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(1)
                report = check_response(client.get(f"/api/reports/{archived['id']}"))
                assert report == archived
                print("[PASS] 后端重启后原令牌与周报仍可用", flush=True)
                with httpx.Client(base_url=base, cookies=revoked, trust_env=False) as logged_out:
                    request = logged_out.build_request("GET", "/api/auth/me", headers={"X-Canteen-Client": "web"})
                    assert "canteen_session=" in request.headers["cookie"]
                    assert logged_out.send(request).status_code == 401
                print("[PASS] 后端重启后已退出的浏览器会话仍失效，未影响另一登录", flush=True)
        finally:
            # 仅清理随机项目构建的默认镜像，--prebuilt 的共用镜像必须保留。
            images = [] if args.prebuilt else ["--rmi", "local"]
            compose("down", "--volumes", "--timeout", "15", *images)


def verify_static_assets(client, html, assets):
    """构建后的 JS 和 CSS 必须按编码协商，解压后的文件必须逐字节相同。"""
    entry = set(re.findall(r'(?:src|href)="(/assets/[^"]+\.(?:js|css))"', html))
    assert entry <= assets and all(p.startswith("/assets/") for p in assets)
    assert {Path(path).suffix for path in entry} == {".css", ".js"}
    original = encoded = 0
    entry_original = entry_encoded = 0
    for path in sorted(assets):
        plain = client.get(path, headers={"Accept-Encoding": "identity"})
        zipped = client.get(path, headers={"Accept-Encoding": "gzip"})
        refused = client.get(path, headers={"Accept-Encoding": "gzip;q=0, identity"})
        for response in (plain, zipped, refused):
            assert response.status_code == 200 and response.content
            assert "immutable" in response.headers["cache-control"]
            assert "accept-encoding" in response.headers["vary"].lower()
            assert response.headers["content-type"] == plain.headers["content-type"]
        assert "content-encoding" not in plain.headers and "content-encoding" not in refused.headers
        assert zipped.headers["content-encoding"] == "gzip"
        assert plain.content == zipped.content == refused.content
        original += plain.num_bytes_downloaded
        encoded += zipped.num_bytes_downloaded
        if path in entry:
            entry_original += plain.num_bytes_downloaded
            entry_encoded += zipped.num_bytes_downloaded
    assert 0 < encoded < original and 0 < entry_encoded < entry_original
    print(f"[PASS] 静态资源编码协商与逐字节核对，全站 {len(assets)} 个 JS/CSS 响应体 {original} → {encoded} 字节，"
          f"其中入口 {len(entry)} 个 {entry_original} → {entry_encoded} 字节", flush=True)


if __name__ == "__main__":
    main()
