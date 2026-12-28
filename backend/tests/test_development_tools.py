"""开发工具只操作临时路径和本次测试的实例。"""
import hashlib
import json
import secrets
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from scripts import benchmark_workflows, dev, probe_llm, scan_secrets
from scripts.verification import live_metrics_succeeded


@settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(writes=st.lists(st.integers(0, 1), min_size=1, max_size=5))
def test_cloned_clients_keep_separate_state(client_factory, writes):
    # 每个样本重新克隆同一个只读模板，交错访问两个 ASGI 应用。
    clients = [client_factory(1)[0] for _ in range(2)]
    titles = [[], []]
    for i, index in enumerate(writes):
        title = f"实例{index} 第{i}条"
        response = clients[index].post("/api/agent/sessions", json={"title": title, "mode": "rule"})
        assert response.status_code == 200
        titles[index].insert(0, title)
    for client, expected in zip(clients, titles, strict=True):
        rows = client.get("/api/agent/sessions").json()["data"]
        assert [row["title"] for row in rows] == expected


@pytest.fixture
def run_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(dev, "RUN_DIR", tmp_path)
    monkeypatch.setattr(dev, "PID_FILE", tmp_path / "backend.pid")
    return tmp_path


@pytest.mark.parametrize("invalid", ["1234", "-1", "123 ../other", "", "9 " + "x" * 32])
def test_stop_refuses_stale_or_malformed_pid_files(run_dir, invalid):
    dev.PID_FILE.write_text(invalid, encoding="utf-8")
    with patch("scripts.dev.subprocess.run") as command, pytest.raises(SystemExit):
        dev.stop()
    command.assert_not_called()
    assert list(run_dir.iterdir()) == [dev.PID_FILE]


def test_stop_targets_only_matching_instance(run_dir):
    class FakeServer:
        started = True
        should_exit = False

        def run(self):
            end = time.monotonic() + 5
            while not self.should_exit and time.monotonic() < end:
                time.sleep(0.02)
            assert self.should_exit

    server = FakeServer()
    unrelated = dev._stop_file("a" * 32)
    unrelated.touch()
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(dev._serve, server)
        for _ in range(100):
            if dev._record():
                break
            time.sleep(.02)
        assert dev._record() and not server.should_exit
        dev.stop()
        pending.result(timeout=5)
    assert list(run_dir.iterdir()) == [unrelated]


@settings(max_examples=10, deadline=None)
@given(blocked=st.integers(1, 5), replaced=st.booleans())
def test_retire_rechecks_ownership_after_sharing_conflicts(blocked, replaced):
    original = ("123", "a" * 32)
    successor = ("456", "b" * 32)
    real_unlink = Path.unlink
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        pid = root / "backend.pid"
        pid.write_text(" ".join(original), encoding="utf-8")
        attempts = 0

        def busy(path, **kwargs):
            nonlocal attempts
            if path == pid:
                attempts += 1
                if attempts <= blocked:
                    if replaced and attempts == blocked:
                        pid.write_text(" ".join(successor), encoding="utf-8")
                    raise PermissionError("模拟共享冲突")
            return real_unlink(path, **kwargs)

        with (patch.object(dev, "RUN_DIR", root), patch.object(dev, "PID_FILE", pid),
              patch.object(Path, "unlink", busy), patch.object(dev.time, "sleep")):
            dev._stop_file(original[1]).touch()
            dev._stop_file(successor[1]).touch()
            dev._retire(original)
            assert dev._record() == (successor if replaced else None)
            assert not dev._stop_file(original[1]).exists()
            assert dev._stop_file(successor[1]).exists()
            assert attempts == blocked + int(not replaced)


def test_permanent_access_error_never_looks_like_a_stopped_server():
    with (patch.object(Path, "read_text", side_effect=PermissionError) as read,
          patch.object(dev.time, "sleep"), pytest.raises(PermissionError)):
        dev._record()
    assert read.call_count == 6


def test_real_uvicorn_stops_only_after_matching_request(run_dir, monkeypatch):
    import uvicorn
    from fastapi import FastAPI

    app = FastAPI()

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(dev._serve, server)
        try:
            for _ in range(250):
                if dev._record() or pending.done():
                    break
                time.sleep(.02)
            assert dev._record() and server.started
            port = server.servers[0].sockets[0].getsockname()[1]
            monkeypatch.setattr(dev, "HEALTH_URL", f"http://127.0.0.1:{port}/api/health")
            assert dev._healthy()
            dev.stop()
            pending.result(timeout=5)
            assert not dev._healthy() and not list(run_dir.iterdir())
        finally:
            server.should_exit = True


@settings(max_examples=8)
@given(kind=st.sampled_from([".mjs", ".patch", ".py", ".ts", ".conf", ".vue", ".yaml", "Dockerfile"]))
def test_scan_covers_config_and_source_without_echoing_values(kind):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        value = secrets.token_hex(20)
        (root / ".env").write_text(f'JWT_SECRET="{value}" # 备注', encoding="utf-8")
        path = root / ("scan" + kind if kind.startswith(".") else kind)
        path.write_text(f'测试\nsecret = "{value}"', encoding="utf-8")
        for folder in ("node_modules", ".run", "dist", ".hypothesis", ".venv"):
            (root / folder).mkdir()
            (root / folder / "ignored.py").write_bytes(b"\xff")
        findings = list(scan_secrets.scan(root, scan_secrets.load_secrets(root)))
        assert len(findings) == 2
        assert all(value not in line and f"{path.name}:2" in line for line in findings)


@settings(max_examples=24, deadline=None)
@given(length=st.integers(3, 19), size=st.integers(1, 15), encoding=st.sampled_from(["utf-8", "utf-16-le"]))
def test_short_secrets_are_detected_across_chunk_boundaries_without_echo(length, size, encoding):
    value = secrets.token_hex(12)[:length]
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / ".env").write_text("LLM_API_KEY=" + value, encoding="utf8")
        configured = scan_secrets.load_secrets(root)
        content = ("prefix:" + value + ":" + value).encode(encoding)
        matches = list(scan_secrets.check_stream(BytesIO(content), len(content), configured, "item", chunk_size=size))
        assert len(matches) == 1 and value not in matches[0] and "LLM_API_KEY" in matches[0]
        with pytest.raises(EOFError):
            list(scan_secrets.check_stream(BytesIO(content), len(content) + 1, configured, "item"))
        (root / "source.ts").write_text(value, encoding="utf8")
        assert len(list(scan_secrets.scan(root, configured))) == 1


def test_history_scanner_reads_every_object_and_does_not_print_the_secret(tmp_path):
    value = secrets.token_urlsafe(16)
    fake_id = b"a" * 40
    raw = ("archived " + value).encode()
    record = fake_id + b" blob " + str(len(raw)).encode() + b"\n" + raw + b"\n"
    with patch("scripts.scan_secrets.subprocess.check_output", return_value=fake_id + b"\n"), \
            patch("scripts.scan_secrets.subprocess.Popen") as launch:
        git = launch.return_value.__enter__.return_value
        git.stdout = BytesIO(record)
        git.wait.return_value = 0
        hits = list(scan_secrets.scan_history(tmp_path, {"LLM_API_KEY": value}))
        assert len(hits) == 1 and value not in hits[0] and fake_id.decode() in hits[0]
        git.stdin.write.assert_called_once_with(fake_id + b"\n")
        git.stdout = BytesIO(record[:-2])
        with pytest.raises(EOFError):
            list(scan_secrets.scan_history(tmp_path, {"LLM_API_KEY": value}))


def test_unpacked_and_archived_builds_are_checked_without_extracting_or_reading_user_data(tmp_path):
    value = secrets.token_urlsafe(18)
    configured = {"JWT_SECRET": value}
    build = tmp_path / "build"
    build.mkdir()
    payload = value.encode("utf-16-le")
    (build / "main.bin").write_bytes(payload)
    archive = tmp_path / "app.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("inside.bin", payload)
    for path in (build, archive):
        hits = list(scan_secrets.scan_build(path, configured))
        assert len(hits) == 1 and value not in hits[0] and "JWT_SECRET" in hits[0]
    assert not (tmp_path / "inside.bin").exists()
    (build / "PortableData").mkdir()
    with pytest.raises(ValueError):
        list(scan_secrets.scan_build(build, configured))


@settings(max_examples=40)
@given(corruption=st.sampled_from(["missing", "duplicate", "fallback", "error", "local",
                                   "blank", "wrong_tool", "denied", "rule"]),
       index=st.integers(0, 4))
def test_live_check_never_accepts_incomplete_or_fallback_events(corruption, index):
    events = [{"type": "mode", "mode": "llm"},
              {"type": "tool_call", "tool": "query_metrics"},
              {"type": "tool_result", "tool": "query_metrics", "status": "ok"},
              {"type": "message", "content": "营收 10 元"},
              {"type": "done", "mode": "llm", "message_id": 2}]
    assert live_metrics_succeeded(events)
    if corruption == "missing":
        events.pop(index)
    elif corruption in {"duplicate", "fallback", "error"}:
        events.insert(index, events[index] if corruption == "duplicate" else {"type": corruption})
    elif corruption == "local":
        events[-1]["answer_source"] = "local"
    elif corruption == "blank":
        events[3]["content"] = "  "
    elif corruption == "wrong_tool":
        events[1]["tool"] = events[2]["tool"] = "analyze_reviews"
    elif corruption == "denied":
        events[2]["status"] = "error"
    else:
        events[-1]["mode"] = "rule"
    assert not live_metrics_succeeded(events)


@settings(max_examples=25)
@given(status=st.one_of(st.just(200), st.integers(100, 599)),
       kind=st.sampled_from(["text", "blank", "invalid", "network"]))
@example(status=200, kind="text")
@example(status=401, kind="text")
@example(status=429, kind="text")
@example(status=500, kind="text")
def test_probe_does_not_log_provider_response(status, kind):
    value = secrets.token_hex(24)
    log = StringIO()
    with patch.object(probe_llm.httpx, "Client") as client, redirect_stdout(log):
        post = client.return_value.__enter__.return_value.post
        response = post.return_value
        response.status_code = status
        response.text = value
        if kind == "network":
            post.side_effect = probe_llm.httpx.ReadError(value)
        elif kind == "invalid":
            response.json.side_effect = ValueError(value)
        else:
            response.json.return_value = {"choices": [{"message": {"content": value if kind == "text" else " "}}]}
        assert probe_llm.probe("offline") == (status == 200 and kind == "text")
    assert value not in log.getvalue()


@settings(max_examples=30, deadline=None)
@given(rounds=st.integers(1, 4), samples=st.integers(1, 6), scale=st.integers(1, 20),
       corruption=st.sampled_from(["size", "digest", "missing", "duplicate", "empty", "nan", "zero",
                                   "data", "absent_hash", "boolean", "no_orders"]))
def test_paired_timing_rejects_incomplete_or_nonequivalent_runs(rounds, samples, scale, corruption):
    def trial(command):
        scenario = command[command.index("--scenario") + 1]
        factor = scale if command[command.index("--root") + 1] == "old" else 1
        timings = {"first": [3 * factor], "repeat": [factor * (i + 1) for i in range(samples)],
                   "after_write": [5 * factor]}
        return json.dumps({"orders": 10, "order_items": 20, "samples_ms": timings,
                           "dataset_sha256": "1" * 64, "output_sha256": hashlib.sha256(scenario.encode()).hexdigest()}).encode()

    with patch.object(benchmark_workflows.subprocess, "check_output", side_effect=trial):
        result = benchmark_workflows.compare_workflows("old", "new", rounds, samples)
    for phases in result["scenarios"].values():
        assert phases["repeat"]["n_per_version"] == samples * rounds
        assert phases["repeat"]["after_ms"] == (samples + 1) / 2
        assert all(p["ratio"] == scale for p in phases.values())
    runs = result["runs"]
    if corruption == "size":
        runs[0]["orders"] += 1
    elif corruption == "digest":
        runs[0]["output_sha256"] = "a" * 64
    elif corruption == "data":
        runs[1]["dataset_sha256"] = "2" * 64
    elif corruption == "absent_hash":
        runs[1].pop("output_sha256")
    elif corruption == "no_orders":
        for record in runs:
            record["orders"] = 0
    elif corruption == "boolean":
        runs[0]["samples_ms"]["after_write"] = [True]
    elif corruption == "missing":
        runs.pop()
    elif corruption == "duplicate":
        runs[0] = runs[1]
    elif corruption == "empty":
        runs[-1]["samples_ms"]["first"].clear()
    else:
        runs[0]["samples_ms"]["repeat"][0] = float("nan") if corruption == "nan" else 0
    with pytest.raises(ValueError):
        benchmark_workflows.paired_summary(runs, rounds, samples)


@settings(max_examples=18)
@given(qty=st.integers(0, 10_000), field=st.sampled_from(
    ["dish_name", "stall_id", "stall_name", "canteen_id", "canteen_name"]))
def test_comparison_preserves_business_values_and_checks_identity(qty, field):
    identity = {"dish_name": "素面", "stall_id": 2, "stall_name": "面档", "canteen_id": 3, "canteen_name": "北区"}
    common = {"dish_id": 1, "dish_name": "素面", "points": [{"actual": qty, "predicted": 9}]}
    old = {"created_at": "old", "params": {"horizon": 7}, "series": [common]}
    new = {"created_at": "new", "archived": False, "series": [{**common, **identity}],
           "params": {**old["params"], "catalog": {"1": identity}, "training_start": "2025-01-01",
                      "dataset_generation": 1}}
    compare = benchmark_workflows.comparable_forecast
    expected = compare(old)
    assert compare(new) == expected
    new["series"][0]["points"] = [{"actual": qty + 1, "predicted": 9}]
    assert compare(new) != expected
    new["series"][0][field] = "错误归属"
    with pytest.raises(ValueError):
        compare(new)
