"""Windows 桌面版的本机服务入口。密钥只通过父进程管道进入内存。"""
import base64
import json
import os
import secrets
import shutil
import socket
import sqlite3
import sys
import threading
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
OWNER = "本机管理员"
PROFILES = ("demo", "personal")


def configure(database, model=None):
    """启动独立工作区。模型配置无效时保留原文件，允许用户离线重新设置。"""
    os.environ.update(
        CANTEEN_ENV_FILE=os.devnull, DATABASE_URL=f"sqlite:///{database.as_posix()}",
        JWT_SECRET=secrets.token_urlsafe(48), JWT_ALGORITHM="HS256", JWT_EXPIRE_HOURS="24",
        SEED_DEMO_USERS="false", BUSINESS_TIMEZONE="Asia/Shanghai", AGENT_MAX_STEPS="8",
        LLM_BASE_URL="", LLM_MODEL="", LLM_API_KEY="",
    )

    # 先用隔离配置加载应用，再只在内存中设置通过校验的模型。密钥不写入子进程环境。
    from app.core.config import Settings, settings

    settings.llm_base_url = settings.llm_model = settings.llm_api_key = ""
    if model is None:
        return True
    if not isinstance(model, dict):
        return False
    try:
        candidate = Settings(_env_file=None, llm_base_url=model.get("url"),
                             llm_model=model.get("name"), llm_api_key=model.get("key"))
    except ValueError:
        return False
    if not candidate.llm_enabled or not candidate.llm_model.strip():
        return False
    settings.llm_base_url = candidate.llm_base_url
    settings.llm_model = candidate.llm_model
    settings.llm_api_key = candidate.llm_api_key
    return True


def prepare_sample(path):
    if path.exists():
        raise FileExistsError("示例库路径已存在")
    configure(path)
    from app.core.database import SessionLocal, engine
    from app.core.migrations import upgrade_database
    from app.services.simulation import generate

    upgrade_database(engine)
    with SessionLocal() as db:
        counts = generate(db, days=180, seed=42, end_date=date(2026, 11, 6))
    engine.dispose()
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",) or db.execute(
                "PRAGMA foreign_key_check").fetchone() is not None:
            raise RuntimeError("示例数据完整性检查失败")
        if db.execute("SELECT count(*) FROM user").fetchone()[0] or counts["orders"] != 259949:
            raise RuntimeError("示例库包含账号或数据规模异常")
    print(json.dumps(counts, ensure_ascii=False), flush=True)


def workspace(root, profile, sample):
    if profile not in PROFILES:
        raise ValueError("未知工作区")
    target = root / "Workspaces" / profile / "canteen.db"
    target.parent.mkdir(parents=True, exist_ok=True)
    if profile == "demo" and not target.exists():
        # 同卷临时文件写完再发布，首次启动中断时不留下半个库。
        with NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as f:
            temp = Path(f.name)
        try:
            shutil.copyfile(sample, temp)
            if not target.exists():
                temp.rename(target)
        finally:
            temp.unlink(missing_ok=True)
    return target


class DesktopOnly:
    """Host、Origin 与每次启动的随机请求头三重约束。原样传递 SSE。"""

    def __init__(self, app, authority, key):
        self.app = app
        self.authority = authority.encode("ascii")
        self.origin = b"http://" + self.authority
        self.key = key.encode("ascii")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":
            return await send({"type": "websocket.close", "code": 1008})
        checked = [(k, v) for k, v in scope["headers"] if k in (b"host", b"origin", b"x-canteen-desktop")]
        headers = dict(checked)
        if (len(checked) != len(headers) or headers.get(b"host") != self.authority
                or headers.get(b"origin", self.origin) != self.origin
                or not secrets.compare_digest(headers.get(b"x-canteen-desktop", b""), self.key)):
            await send({"type": "http.response.start", "status": 403, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return

        async def secured(message):
            if message["type"] == "http.response.start":
                message["headers"].extend([
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"x-frame-options", b"DENY"),
                    (b"content-security-policy", (b"default-src 'self'; style-src 'self' 'unsafe-inline'; "
                     b"img-src 'self' data: blob:; font-src 'self' data:; frame-ancestors 'none'; "
                     b"object-src 'none'; base-uri 'none'; form-action 'none'")),
                ])
                if not scope["path"].startswith("/assets/"):
                    message["headers"].append((b"cache-control", b"no-store"))
            await send(message)

        await self.app(scope, receive, secured)


def create_desktop_app(profile, database, web, *, model_unavailable=False):
    from app.api import include_routers
    from app.core.config import settings
    from app.core.database import SessionLocal, engine, get_db
    from app.core.deps import get_current_user, require_manager
    from app.core.exceptions import register_exception_handlers
    from app.core.migrations import upgrade_database
    from app.core.request_limits import RequestLimits
    from app.core.response import ok
    from app.core.security import create_token, hash_password
    from app.models import Order, User
    from fastapi import Depends, FastAPI, HTTPException
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    settings.validate_signing_key()
    upgrade_database(engine)
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.username != OWNER).limit(1)) is not None:
            raise RuntimeError("此库含其他账户，不能作为膳见本地工作区")
        owner = db.scalar(select(User).where(User.username == OWNER))
        if owner is None:
            owner = User(username=OWNER, role="admin", password_hash=hash_password(secrets.token_urlsafe(32)))
            db.add(owner)
            db.commit()
        if owner.role != "admin":
            raise RuntimeError("本机账户权限不正确，不能自动授权")
        owner_id = owner.id

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(RequestLimits)
    register_exception_handlers(app)
    include_routers(app)
    app.state.session_factory = SessionLocal

    Database = Annotated[Session, Depends(get_db)]

    @app.post("/api/desktop/session")
    def sign_in(db: Database):
        user = db.get(User, owner_id)
        if not user or user.username != OWNER or user.role != "admin":
            raise HTTPException(403)
        return ok({
            "token": create_token(user.id, user.role, user.session_version),
            "user": {"id": user.id, "username": user.username, "role": user.role},
            "profile": profile, "model": settings.llm_model if settings.llm_enabled else "",
            "modelUnavailable": model_unavailable,
            "endpoint": settings.llm_base_url if settings.llm_enabled else "",
        })

    @app.get("/api/desktop/status", dependencies=[Depends(get_current_user)])
    def status(db: Database):
        last = db.scalar(select(func.max(Order.dining_time)))
        return ok({"latest": str(last.date()) if last else None})

    class SnapshotResponse(FileResponse):
        async def __call__(self, scope, receive, send):
            try:
                await super().__call__(scope, receive, send)
            finally:
                Path(self.path).unlink(missing_ok=True)

    @app.post("/api/desktop/backup", dependencies=[Depends(require_manager)])
    def backup():
        # SQLite 在线备份会纳入 WAL 已提交的数据。临时副本只在传输期间存在。
        with NamedTemporaryFile(dir=database.parent, suffix=".snapshot", delete=False) as out:
            path = Path(out.name)
        try:
            from contextlib import closing
            with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(path)) as dest:
                source.backup(dest)
                dest.execute("PRAGMA journal_mode=DELETE")
                if (dest.execute("PRAGMA quick_check").fetchone() != ("ok",)
                        or dest.execute("PRAGMA foreign_key_check").fetchone() is not None):
                    raise HTTPException(500, "备份核对失败")
            return SnapshotResponse(path, filename=f"canteen-{profile}-{date.today()}.db",
                                    media_type="application/octet-stream")
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    app.mount("/assets", StaticFiles(directory=web / "assets"))

    @app.get("/{page:path}")
    def index(page: str):
        if page.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(web / "index.html")

    return app


def serve():
    line = sys.stdin.buffer.readline(65536)
    if not line.endswith(b"\n") or len(line) >= 65536:
        raise ValueError("桌面启动参数不完整")
    options = json.loads(base64.b64decode(line.strip(), validate=True))
    key = options["key"]
    if not isinstance(key, str) or len(key) < 40 or not key.isascii():
        raise ValueError("缺少桌面会话凭据")
    profile = options["profile"]
    database = workspace(Path(options["home"]), profile, ROOT / "sample.db")
    configured = configure(database, options.get("model"))
    del options, line
    import uvicorn

    app = create_desktop_app(profile, database, ROOT / "www", model_unavailable=not configured)
    os.environ.pop("JWT_SECRET", None)
    from app.core.database import engine

    with socket.socket() as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", 0))
        authority = f"127.0.0.1:{sock.getsockname()[1]}"

        class DesktopServer(uvicorn.Server):
            async def startup(self, sockets=None):
                await super().startup(sockets)
                if self.started:
                    print("READY " + authority, flush=True)

        guarded = DesktopOnly(app, authority, key)
        server = DesktopServer(uvicorn.Config(
            guarded, access_log=False, log_level="warning", proxy_headers=False, ws="none",
            server_header=False, timeout_keep_alive=10, timeout_graceful_shutdown=45,
        ))

        def watch_parent():
            # 正常退出时父进程关闭管道。桌面进程意外消失时也会收到 EOF。
            try:
                sys.stdin.buffer.readline()
            finally:
                server.should_exit = True

        threading.Thread(target=watch_parent, daemon=True).start()
        try:
            server.run(sockets=[sock])
        finally:
            engine.dispose()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--prepare-sample":
        prepare_sample(Path(sys.argv[2]).resolve())
    elif len(sys.argv) == 1:
        serve()
    else:
        raise SystemExit("请使用膳见桌面程序启动")
