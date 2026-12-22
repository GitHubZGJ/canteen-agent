"""开发服务器启停。每次启动使用独立的停止文件，绝不按历史 PID 结束系统进程。"""
import argparse
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.request
from http.client import HTTPException
from pathlib import Path
from threading import Event, Thread

BACKEND = Path(__file__).resolve().parents[1]
RUN_DIR = BACKEND.parent / ".run"
PID_FILE = RUN_DIR / "backend.pid"
LOG_FILE = RUN_DIR / "backend.log"
HEALTH_URL = "http://127.0.0.1:8000/api/health"


def _healthy() -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=1) as resp:
            return resp.status == 200
    except (OSError, HTTPException):
        return False


def _retry_busy(action):
    """Windows 读取中的文件可能暂时无法被替换或删除。永久权限错误必须上报。"""
    for attempt in range(6):
        try:
            return action()
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.01 * (2 ** attempt))


def _record():
    try:
        value = _retry_busy(lambda: PID_FILE.read_text(encoding="utf-8")).strip()
    except FileNotFoundError:
        return None
    match = re.fullmatch(r"([1-9][0-9]{0,9}) ([a-f0-9]{32})", value)
    return match.groups() if match else None


def _stop_file(instance):
    return RUN_DIR / f"backend-{instance}.stop"


def _retire(record):
    def remove_own_record():
        # 等待期间新实例可能已登记，每次重试都要重新核验。
        if _record() == record:
            PID_FILE.unlink(missing_ok=True)

    _retry_busy(remove_own_record)
    _retry_busy(lambda: _stop_file(record[1]).unlink(missing_ok=True))


def _serve(server):
    """仅在 Uvicorn 绑定端口后登记实例，避免启动失败覆盖正在运行的服务。"""
    instance = secrets.token_hex(16)
    pid = str(os.getpid())
    stop_file = _stop_file(instance)
    finished = Event()
    failures = []

    def watch():
        while not server.started:
            if finished.wait(0.1):
                return
        temp = PID_FILE.with_suffix(f".{instance}.tmp")
        try:
            temp.write_text(f"{pid} {instance}", encoding="utf-8")
            _retry_busy(lambda: temp.replace(PID_FILE))
        except OSError as exc:
            failures.append(exc)
            server.should_exit = True
            _retry_busy(lambda: temp.unlink(missing_ok=True))
            return
        while not finished.wait(0.2):
            if stop_file.is_file():
                server.should_exit = True
                return

    watcher = Thread(target=watch, daemon=True)
    watcher.start()
    try:
        server.run()
    finally:
        finished.set()
        watcher.join()
        _retire((pid, instance))
    if failures:
        raise failures[0]


def start() -> None:
    if _healthy():
        print("本机 8000 端口已有服务响应，未另行启动。")
        return
    RUN_DIR.mkdir(exist_ok=True)
    previous = _record()
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    with open(LOG_FILE, "ab") as log:
        proc = subprocess.Popen([sys.executable, "-m", "scripts.dev", "_serve"],
                                cwd=BACKEND, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                start_new_session=os.name != "nt", creationflags=flags)
    for _ in range(60):
        if proc.poll() is not None:
            break
        record = _record()
        if record and record != previous and _healthy():
            print(f"启动成功 PID={record[0]}，日志 {LOG_FILE}")
            return
        time.sleep(0.5)
    sys.exit(f"启动失败或超时，请检查日志 {LOG_FILE}")


def stop() -> None:
    record = _record()
    if not record:
        if PID_FILE.exists():
            sys.exit("旧版或损坏的 PID 记录，无法识别实例，未停止任何进程。")
        print("无运行实例记录")
        return
    pid, instance = record
    request = _stop_file(instance)
    request.touch()
    for _ in range(100):
        if _record() != record:
            print(f"已停止 PID={pid}")
            return
        time.sleep(0.2)
    sys.exit("未收到实例退出确认。请检查运行状态与日志，未强制结束进程。")


def status() -> None:
    record = _record()
    print(f"记录的 PID={record[0] if record else '无'}，健康检查={'通过' if _healthy() else '未通过'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="后端开发服务器启停")
    parser.add_argument("action", choices=["start", "stop", "status", "_serve"])
    action = parser.parse_args().action
    if action == "_serve":
        import uvicorn

        _serve(uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1", port=8000)))
    else:
        {"start": start, "stop": stop, "status": status}[action]()
