"""在独立临时目录运行 Windows 成品，调试端口仅供本次验收使用。"""
import argparse
import ctypes
import hashlib
import http.client
import json
import os
import secrets
import shutil
import socket
import sqlite3
import statistics
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
STAGING = ROOT / ".run"
USER = ctypes.WinDLL("user32", use_last_error=True)
VISIT = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
USER.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
USER.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
USER.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
USER.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
USER.EnumChildWindows.argtypes = [wintypes.HWND, VISIT, wintypes.LPARAM]
USER.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


def passed(text):
    print("[PASS]", text, flush=True)


def windows(pid):
    found = []

    @VISIT
    def visit(handle, _):
        owner = wintypes.DWORD()
        USER.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value == pid:
            name = ctypes.create_unicode_buffer(200)
            kind = ctypes.create_unicode_buffer(128)
            USER.GetWindowTextW(handle, name, len(name))
            USER.GetClassNameW(handle, kind, len(kind))
            found.append((handle, kind.value, name.value))
        return True

    USER.EnumWindows(visit, 0)
    return found


def save_dialog(process, destination):
    """只处理本次验收进程自己的原生另存为窗口，目标必须是临时目录中的新文件。"""
    assert destination.parent.name.startswith("desktop-qa-") and not destination.exists()
    deadline = time.monotonic() + 30
    sent = False
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError("程序在另存为期间关闭")
        if destination.exists() and destination.stat().st_size > 0:
            return
        if not sent:
            for dialog, kind, _ in windows(process.pid):
                if kind != "#32770":
                    continue
                field = filename_field(dialog, destination.suffix)
                if field:
                    path = ctypes.create_unicode_buffer(str(destination))
                    USER.SendMessageW(field, 0x000C, 0, ctypes.addressof(path))  # WM_SETTEXT
                    USER.PostMessageW(dialog, 0x0111, 1, 0)  # WM_COMMAND / IDOK
                    sent = True
                    break
        time.sleep(0.15)
    raise AssertionError(f"另存为 {destination.suffix} 超时，已提交路径 {sent}")


def filename_field(dialog, ext):
    fields = []

    @VISIT
    def visit(child, _):
        kind = ctypes.create_unicode_buffer(128)
        USER.GetClassNameW(child, kind, len(kind))
        if kind.value == "Edit":
            name = ctypes.create_unicode_buffer(512)
            USER.SendMessageW(child, 0x000D, len(name), ctypes.addressof(name))  # WM_GETTEXT
            if name.value.lower().endswith(ext):
                fields.append(child)
        return True

    USER.EnumChildWindows(dialog, visit, 0)
    return fields[0] if len(fields) == 1 else None


def close_window(process):
    if process.poll() is not None:
        return
    for handle, kind, name in windows(process.pid):
        if kind == "#32770" or name == "膳见 · 食堂助手":
            USER.PostMessageW(handle, 0x10, 0, 0)
    try:
        process.wait(timeout=60)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise AssertionError("验收进程不能正常退出") from None


def get(port, path, timeout=2):
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)) as conn:
        conn.request("GET", path)
        response = conn.getresponse()
        return response.status, response.read()


def wait_page(process, port, previous=0, timeout=55):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if process.poll() is not None:
            raise AssertionError("桌面进程提前退出")
        try:
            for target in json.loads(get(port, "/json/list")[1]):
                url = urlsplit(target["url"])
                if (target["type"] == "page" and url.hostname == "127.0.0.1" and url.path == "/agent"
                        and url.port and previous != url.port):
                    return url.port
        except (OSError, http.client.HTTPException, ValueError):
            pass
        time.sleep(0.2)
    raise AssertionError("未发现预期的桌面页面")


def assert_stopped(port):
    until = time.monotonic() + 12
    while time.monotonic() < until:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return
        time.sleep(0.2)
    raise AssertionError("工作区端口仍在监听")


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def manifest(root):
    return {str(item.relative_to(root)): file_hash(item) for item in root.rglob("*") if item.is_file()}


def prepare(dist, app, installer):
    original = dist / "CanteenDesk"
    if (original / "PortableData").exists() or (original / "Uninstall.exe").exists():
        raise RuntimeError("只验收未运行过的构建输出")
    if not installer:
        shutil.copytree(original, app)
        return
    setup = dist / "膳见-安装程序.exe"
    if file_hash(setup) != (dist / "SHA256.txt").read_text(encoding="utf8").split()[0]:
        raise RuntimeError("安装包哈希不符")
    # NSIS 规定 /D 必须在最后，即使路径带空格也不加引号。
    subprocess.run(f'"{setup}" /S /PORTABLE /D={app}', executable=str(setup), check=True, timeout=240)
    actual = manifest(app)
    assert (app / "膳见.exe").is_file() and actual == manifest(original), "解包文件与构建目录不同"
    passed(f"安装包校验和及独立解包逐文件比对，{len(actual)} 个文件")


def inspect_db(path, orders):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("pragma quick_check").fetchone() == ("ok",)
        assert db.execute("pragma foreign_key_check").fetchone() is None
        assert db.execute("select count(*) from orders").fetchone() == (orders,)
        assert db.execute("select username from user").fetchall() == [("本机管理员",)]


@contextmanager
def local_model():
    """仅绑定回环的契约桩。先返回 503，再验证同一会话恢复，禁止请求真实服务。"""
    token = secrets.token_urlsafe(32)
    requests = []

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            valid = (self.path == "/v1/chat/completions"
                     and self.headers.get("Authorization") == "Bearer " + token
                     and body.get("model") == "local-test" and len(body.get("tools", [])) == 8)
            requests.append((valid, body["messages"][-1]["content"]))
            data = json.dumps({"choices": [{"message": {"content": "本机模拟服务已回复"}}]}).encode()
            self.send_response(200 if valid and len(requests) == 2 else 503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield {"DESK_TEST_PORT": str(server.server_port), "DESK_TEST_TOKEN": token}
        finally:
            server.shutdown()
            worker.join(timeout=5)
    assert requests == [(True, "测试服务失败时查询营收"), (True, "再次尝试模型服务")]
    passed("回环模型只收到两次预期请求，规则会话未发送，凭据及 8 个工具定义正确")


def run_app(app, screenshots, stages, model=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        debug = sock.getsockname()[1]
    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
        f"--remote-debugging-port={debug} --remote-debugging-address=127.0.0.1")
    command = [app / "膳见.exe", "--portable"]
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    home = app / "PortableData"
    start = time.monotonic()
    process = subprocess.Popen(command, cwd=app, env=env, startupinfo=startup)
    port = 0
    try:
        port = wait_page(process, debug)
        assert get(port, "/agent")[0] == 403
        assert any(name == "膳见 · 食堂助手" for _, _, name in windows(process.pid))
        passed(f"真实 Windows 窗口和独立服务已启动，普通请求被拒绝，耗时 {time.monotonic()-start:.2f} 秒")
        if stages != ["ready"]:
            subprocess.run(command, cwd=app, env=env, startupinfo=startup, timeout=12, check=True)
            assert process.poll() is None
            passed("重复启动复用原窗口")
        for stage in stages:
            cmd = ["node", "scripts/verify_desktop.mjs", str(debug), str(port), str(screenshots), stage]
            if stage.startswith("export-"):
                ext = stage.split("-")[-1]
                dest = app.parent / ("验收文件." + ext)
                with ThreadPoolExecutor(max_workers=1) as pool:
                    task = pool.submit(save_dialog, process, dest)
                    subprocess.run(cmd + [dest], cwd=ROOT / "frontend", check=True, timeout=65)
                    task.result()
                if ext == "db":
                    inspect_db(dest, 259949)
                elif ext == "csv":
                    assert "name" in dest.read_text(encoding="utf-8-sig").splitlines()[0]
                else:
                    assert "周报" in dest.read_text(encoding="utf-8-sig")
                passed("Windows 原生另存为及文件内容校验 " + ext)
            else:
                subprocess.run(cmd, cwd=ROOT / "frontend", check=True, timeout=125,
                               env={**os.environ, **(model or {})})
            if stage == "ready":
                ready_seconds = time.monotonic() - start
            if stage.startswith("switch-") or stage in ("configure-model", "clear-model"):
                old = port
                port = wait_page(process, debug, old)
                assert_stopped(old)
                passed("切换后旧服务已停止")
                credentials = home / "Workspaces/demo/model.dat"
                if stage == "configure-model":
                    token = model["DESK_TEST_TOKEN"].encode("ascii")
                    assert credentials.exists() and token not in credentials.read_bytes()
                    assert token not in (home / "desktop.log").read_bytes()
                    passed("模型凭据文件与运行日志中均无明文测试密钥")
                if stage == "clear-model":
                    assert not credentials.exists()
                    passed("停用模型已删除工作区凭据文件")
    except BaseException:
        log = home / "desktop.log"
        if log.is_file():
            print(log.read_text(encoding="utf8")[-800:], flush=True)
        print("测试窗口", [(kind, name) for _, kind, name in windows(process.pid) if name], flush=True)
        raise
    finally:
        close_window(process)
    assert process.returncode == 0 and port
    assert_stopped(port)
    passed("正常关窗并释放独立本机端口")
    if stages == ["ready"]:
        return round(ready_seconds, 3)
    return None


def compare_startup(dist, screenshots, count):
    """仅移除副本中的第三方预编译缓存，交替先后次序。每次使用全新用户目录。"""
    original = dist / "CanteenDesk"
    if (original / "PortableData").exists() or (original / "Uninstall.exe").exists():
        raise RuntimeError("请使用原始构建结果")
    if not any((original / "service/runtime/Lib").rglob("*.pyc")):
        raise RuntimeError("没有找到构建时预编译的字节码")
    pairs = []
    for iteration in range(count):
        order = ["source", "precompiled"]
        if iteration % 2:
            order.reverse()
        sample = {}
        for variant in order:
            with tempfile.TemporaryDirectory(prefix="desktop-qa-", dir=STAGING, ignore_cleanup_errors=True) as tmp:
                app = Path(tmp) / "膳见 桌面"
                ignore = shutil.ignore_patterns("__pycache__") if variant == "source" else None
                shutil.copytree(original, app, ignore=ignore)
                sample[variant] = run_app(app, screenshots, ["ready"])
        pairs.append(sample)
    medians = {k: statistics.median(p[k] for p in pairs) for k in pairs[0]}
    result = {"seconds": pairs, "medians": medians, "speedup": medians["source"] / medians["precompiled"]}
    print(json.dumps(result, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=ROOT / "desktop/dist")
    parser.add_argument("--installer", action="store_true")
    parser.add_argument("--screenshots", type=Path, default=STAGING / "desktop-ui")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--exports-only", action="store_true")
    parser.add_argument("--model-only", action="store_true")
    parser.add_argument("--startup-pairs", type=int, choices=range(1, 11), metavar="1..10")
    args = parser.parse_args()
    screenshots = args.screenshots.resolve()
    screenshots.mkdir(parents=True, exist_ok=True)
    STAGING.mkdir(parents=True, exist_ok=True)
    if args.startup_pairs:
        compare_startup(args.dist.resolve(), screenshots, args.startup_pairs)
        return
    with tempfile.TemporaryDirectory(prefix="desktop-qa-", dir=STAGING, ignore_cleanup_errors=True) as tmp:
        app = Path(tmp) / "膳见 桌面"
        prepare(args.dist.resolve(), app, args.installer)
        model_stages = ["configure-model", "clear-model", "offline-again"]
        if args.model_only:
            with local_model() as model:
                run_app(app, screenshots, model_stages, model)
            return
        exports = ["export-db", "export-csv", "export-md"]
        if args.exports_only:
            run_app(app, screenshots, exports)
            return
        stages = ["demo", *exports, "switch-personal", "personal", "switch-demo"]
        run_app(app, screenshots, ["smoke"] if args.smoke else stages)
        data = app / "PortableData/Workspaces"
        inspect_db(data / "demo/canteen.db", 259949)
        if not args.smoke:
            personal = data / "personal/canteen.db"
            inspect_db(personal, 1)
            with closing(sqlite3.connect(personal.as_uri() + "?mode=ro", uri=True)) as db:
                assert db.execute("SELECT name FROM canteen").fetchall() == [("北苑食堂",)]
                assert db.execute("SELECT name FROM stall").fetchall() == [("面食",)]
                assert db.execute("SELECT amount, date(dining_time) FROM orders").fetchall() == [(28.5, "2026-10-03")]
                assert db.execute("SELECT count(*), avg(rating) FROM review").fetchone() == (2, 3.0)
                assert db.execute("SELECT count(*) FROM operation_log WHERE action='data.correct_time'").fetchone() == (1,)
                for table in ("suggestion", "optimization_run", "report"):
                    assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
                passed("磁盘复核通过，时间更正只记一次，评价 2 条均分 3，无意外工单、优化或周报")
                assert db.execute("SELECT source FROM dataset_origin").fetchone() == ("csv",)
            passed("个人工作区仅含导入的食堂、档口和一单 28.50 元，来源为 CSV")
            with local_model() as model:
                run_app(app, screenshots, ["reopen", *model_stages], model)
            assert not list(data.rglob("*.snapshot")), "备份临时文件未清除"
        passed("各工作区的账户、订单量、外键和数据库一致性")


if __name__ == "__main__":
    main()
