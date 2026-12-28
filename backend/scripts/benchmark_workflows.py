"""在临时 SQLite 与本地 HTTP 服务上比较首次、重复及数据更新后的真实操作。"""
import argparse
import hashlib
import json
import math
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Thread

import uvicorn
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ("forecast", "dashboard", "mixed")
PHASES = ("first", "repeat", "after_write")


def business_digest(db):
    """逐行核对七张经营表。排除菜品创建时间，跨版本对照前单独确认模拟评价没有导入标识。"""
    from app.models import Canteen, Dish, Order, OrderItem, Review, Stall, WasteRecord

    digest = hashlib.sha256()
    for model in (Canteen, Stall, Dish, Order, OrderItem, Review, WasteRecord):
        table = model.__table__
        columns = list(table.columns.keys())
        if model is Dish:
            columns.remove("created_at")
        elif model is Review and "import_key" in columns:
            if db.scalar(text("SELECT COUNT(*) FROM review WHERE import_key IS NOT NULL")):
                raise ValueError("基准模拟库混入了外部导入的评价")
            columns.remove("import_key")
        columns = ",".join(columns)
        digest.update(table.name.encode())
        for row in db.connection().exec_driver_sql(f"SELECT {columns} FROM {table.name} ORDER BY id"):
            digest.update((repr(tuple(row)) + "\n").encode())
    return digest.hexdigest()


def comparable_forecast(detail):
    """对比两版共有的结果，另验新版的菜品快照。保留每个预测点、实际量、名称和模型指标。"""
    params = detail["params"].copy()
    series = [dict(row) for row in detail["series"]]
    if "catalog" in params:
        catalog = params.pop("catalog")
        if (detail.get("archived") is not False or not params.pop("training_start")
                or params.pop("dataset_generation") < 0 or not series):
            raise ValueError("新回测未绑定有效的当前数据集")
        for row in series:
            identity = catalog[str(row["dish_id"])]
            if row["dish_name"] != identity["dish_name"]:
                raise ValueError("回测菜名与运行快照不一致")
            for field in ("stall_id", "stall_name", "canteen_id", "canteen_name"):
                if row.pop(field) != identity[field]:
                    raise ValueError("回测档口或食堂与运行快照不一致")
    result = {**detail, "params": params, "series": series}
    result.pop("created_at")
    if "catalog" in detail["params"]:
        result.pop("archived")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="待测源码和 frontend/dist 所在目录")
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--acceptance", action="store_true", help="使用隔离库运行 M1–M4 与 UI 验收")
    parser.add_argument("--ui-only", action="store_true", help="仅运行隔离浏览器验收，使用 60 天数据")
    parser.add_argument("--screenshots", type=Path, help="可选，保留隔离验收的浏览器截图")
    parser.add_argument("--scenario", choices=SCENARIOS, help="独立运行其中一个场景")
    parser.add_argument("--compare", type=Path, help="指定可信的旧版工作树，与 --root 交替测量并输出 JSON")
    parser.add_argument("--rounds", type=int, help="配对轮数，默认 5")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出单场景原始样本和末次结果校验值")
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("samples must be positive")
    root = args.root.resolve()
    check_ui = args.acceptance or args.ui_only
    if args.compare is not None:
        if check_ui or args.scenario or args.json or args.screenshots:
            parser.error("--compare 仅用于三场景配对计时")
        if args.compare.resolve() == root:
            parser.error("基线和当前工作树必须不同")
        if args.rounds is not None and args.rounds < 1:
            parser.error("--rounds 必须是正整数")
        report = compare_workflows(args.compare.resolve(), root, args.rounds or 5, args.samples)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    if args.rounds is not None or (args.json and (check_ui or not args.scenario)):
        parser.error("--rounds 仅用于 --compare，--json 仅用于单场景计时")
    if not check_ui and args.scenario is None:
        for scenario in SCENARIOS:
            subprocess.run([sys.executable, "-X", "utf8", __file__, "--root", str(root),
                            "--samples", str(args.samples), "--scenario", scenario], check=True)
        return
    sys.path.insert(0, str(root / "backend"))
    with TemporaryDirectory(prefix="canteen-benchmark-") as tmp, socket.socket() as sock:
        env_file = Path(tmp) / "isolated.env"
        env_file.touch()
        os.environ.update(CANTEEN_ENV_FILE=str(env_file), DATABASE_URL=f"sqlite:///{Path(tmp).as_posix()}/bench.db",
                          JWT_SECRET=secrets.token_urlsafe(48), SEED_DEMO_USERS="true", JWT_EXPIRE_HOURS="24",
                          BUSINESS_TIMEZONE="Asia/Shanghai", AGENT_MAX_STEPS="8", JWT_ALGORITHM="HS256",
                          LLM_BASE_URL="", LLM_API_KEY="", LLM_MODEL="")
        from app.core.database import SessionLocal, engine
        from app.main import app, run_migrations
        from app.services.forecast_service import run_forecast
        from scripts.generate_data import generate

        if check_ui:
            from app.core.config import settings
            if settings.llm_enabled:
                raise RuntimeError("临时验收环境加载了外部模型配置")
        dist = root / "frontend/dist"
        run_migrations()
        with SessionLocal() as db, open(os.devnull, "w") as quiet, redirect_stdout(quiet):
            started = time.perf_counter()
            counts = generate(db, days=60 if args.ui_only and not args.acceptance else 180,
                              seed=42, end_date=date(2026, 11, 6))
            generation_ms = round((time.perf_counter() - started) * 1000, 2)
        if not args.json:
            print(f"orders={counts['orders']} items={counts['order_item']}", flush=True)
        app.mount("/assets", StaticFiles(directory=dist / "assets"))

        @app.get("/{page:path}", include_in_schema=False)
        def spa(page: str):
            return FileResponse(dist / "index.html")

        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(400):
                if server.started:
                    break
                time.sleep(.05)
            if not server.started:
                raise RuntimeError("临时应用启动失败")
            if check_ui:
                for stage in (range(1, 5) if args.acceptance else ()):
                    subprocess.run([sys.executable, "-X", "utf8", f"scripts/verify_m{stage}.py",
                                    *(["--offline"] if stage == 4 else [])],
                                   cwd=root / "backend", check=True)
                subprocess.run(["node", "scripts/ui_check.mjs"], cwd=root / "frontend", check=True,
                               env={**os.environ, "UI_BASE_URL": url,
                                    "UI_SCREENSHOT_DIR": str(args.screenshots.resolve()) if args.screenshots else tmp})
                return
            scenario = args.scenario
            timings = {}
            for phase, count in (("first", 1), ("repeat", args.samples), ("after_write", 1)):
                if phase == "after_write":
                    with engine.begin() as conn:
                        item = conn.execute(text(
                            "SELECT oi.id, oi.order_id, oi.price FROM order_item oi JOIN orders o "
                            "ON o.id=oi.order_id WHERE oi.dish_id=1 AND o.dining_time >= :day "
                            "ORDER BY o.dining_time, oi.id LIMIT 1"
                        ), {"day": "2026-10-17"}).one()
                        conn.execute(text("UPDATE order_item SET quantity=quantity+1, amount=amount+price "
                                          "WHERE id=:id"), {"id": item.id})
                        conn.execute(text("UPDATE orders SET amount=amount+:price WHERE id=:id"),
                                     {"price": item.price, "id": item.order_id})
                if scenario == "forecast":
                    samples = []
                    for _ in range(count):
                        with SessionLocal() as db:
                            then = time.perf_counter()
                            result = run_forecast(db, 1, 14, 1.1)
                            samples.append((time.perf_counter() - then) * 1000)
                            assert result["run_id"] > 0
                else:
                    data = subprocess.check_output(
                        ["node", "scripts/measure_flow.mjs", url, scenario, str(count),
                         "web" if (root / "backend/app/core/web_session.py").is_file() else "legacy"],
                        cwd=ROOT / "frontend", timeout=600)
                    samples = json.loads(data)
                timings[phase] = [round(n, 2) for n in samples]
                if not args.json:
                    print(f"{scenario} {phase} median_ms={median(samples):.2f} "
                          f"samples_ms={timings[phase]}", flush=True)
            # 在计时结束后核对最后一次操作的业务输出，时间戳不参与比较。
            with SessionLocal() as db:
                if scenario == "forecast":
                    from app.services.forecast_service import get_run
                    detail = get_run(db, result["run_id"])
                    output = {"run": result, "detail": comparable_forecast(detail)}
                elif scenario == "dashboard":
                    from app.services import dashboard_service as dash
                    output = {f.__name__: f(db, None, None)
                              for f in (dash.overview, dash.trend, dash.heatmap)}
                    output["ranking"] = dash.ranking(db, None, None, "stall", 8)
                else:
                    from sqlalchemy import select

                    from app.models import Report
                    output = db.scalar(select(Report.content_md).order_by(Report.id.desc()).limit(1))
                if not output:
                    raise RuntimeError("末次操作没有可核验的业务结果")
                payload = json.dumps(output, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
                digest = hashlib.sha256(payload).hexdigest()
                if args.json:
                    print(json.dumps({"orders": counts["orders"], "order_items": counts["order_item"],
                                      "generation_ms": generation_ms, "samples_ms": timings,
                                      "dataset_sha256": business_digest(db), "output_sha256": digest}))
                else:
                    print(f"{scenario} output_sha256={digest}", flush=True)
        finally:
            server.should_exit = True
            thread.join(30)
            engine.dispose()


def paired_summary(runs, rounds, samples):
    """逐轮校验业务输出和样本数。汇总每阶段全部样本，不取各轮最快值。"""
    if rounds < 1 or samples < 1 or len(runs) != len(SCENARIOS) * 2 * rounds:
        raise ValueError("配对次数不完整")
    if any(type(r[k]) is not int or r[k] <= 0 for r in runs for k in ("orders", "order_items")):
        raise ValueError("缺少有效订单或明细")
    if len({(r["orders"], r["order_items"]) for r in runs}) != 1:
        raise ValueError("基准数据规模不一致")
    for row in runs:
        if any(not re.fullmatch("[0-9a-f]{64}", row.get(k) or "") for k in ("dataset_sha256", "output_sha256")):
            raise ValueError("缺少有效校验值")
    if len({r["dataset_sha256"] for r in runs}) != 1:
        raise ValueError("更新后七张经营表不一致，拒绝计算提速倍数")
    summary = {}
    for scenario in SCENARIOS:
        rows = [r for r in runs if r["case"] == scenario]
        pairs = {(r["round"], r["side"]) for r in rows}
        if pairs != {(i, side) for i in range(1, rounds + 1) for side in ("before", "after")}:
            raise ValueError(f"{scenario} 缺少配对样本")
        if len({r["output_sha256"] for r in rows}) != 1:
            raise ValueError(f"{scenario} 末次业务结果不一致，拒绝计算提速倍数")
        summary[scenario] = {}
        for phase in PHASES:
            n = samples if phase == "repeat" else 1
            values = {"before": [], "after": []}
            for row in rows:
                series = row["samples_ms"].get(phase, [])
                if len(series) != n or any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in series):
                    raise ValueError(f"{scenario} {phase} 样本无效")
                values[row["side"]].extend(series)
            old, new = median(values["before"]), median(values["after"])
            summary[scenario][phase] = {"n_per_version": n * rounds, "before_ms": old, "after_ms": new,
                                        "ratio": round(old / new, 4)}
    return summary


def compare_workflows(baseline, current, rounds, samples):
    if min(rounds, samples) < 1:
        raise ValueError("轮数和样本数必须为正数")
    runs = []
    for i in range(rounds):
        offset = i % len(SCENARIOS)
        for j, name in enumerate(SCENARIOS[offset:] + SCENARIOS[:offset]):
            versions = [("before", baseline), ("after", current)]
            if (i + j) % 2:
                versions.reverse()
            for side, root in versions:
                print(f"[{i + 1}/{rounds}] {name} {side}", file=sys.stderr, flush=True)
                output = subprocess.check_output([sys.executable, "-X", "utf8", __file__, "--root", str(root),
                                                  "--scenario", name, "--samples", str(samples), "--json"])
                runs.append({"round": i + 1, "case": name, "side": side, **json.loads(output)})
        # 每轮结束即检查全部已收集样本，避免发现错误后还继续余下的长时间测量。
        summary = paired_summary(runs, i + 1, samples)
    return {"unit": "ms", "rounds": rounds, "repeat_samples": samples,
            "scenarios": summary, "runs": runs}


if __name__ == "__main__":
    main()
