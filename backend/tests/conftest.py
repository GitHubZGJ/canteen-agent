"""测试夹具：临时 SQLite + 依赖覆盖，不触碰真实库（不启用 lifespan）。"""
import secrets
import sqlite3
from contextlib import closing
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import hash_password
from app.main import create_app
from app.models.user import User
from app.services import auth_service
from scripts.verification import login_headers


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    monkeypatch.setattr(auth_service, "attempts", auth_service.LoginAttempts())
    monkeypatch.setattr(settings, "jwt_secret", secrets.token_urlsafe(48))
    # 夹具明确使用演示账号，正式模式的拒绝逻辑在独立用例中覆盖。
    monkeypatch.setattr(settings, "seed_demo_users", True)
    for key in ("llm_api_key", "llm_base_url", "llm_model"):
        monkeypatch.setattr(settings, key, "")


def _test_engine(path):
    engine = create_engine(
        f"sqlite:///{path.as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def enforce_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


@pytest.fixture(scope="session")
def templates(tmp_path_factory, passwords):
    """每种规模只生成一次。仅以只读连接打开模板，所有测试写入各自的副本。"""
    from app.services.simulation import generate

    folder = tmp_path_factory.mktemp("canteen-templates")
    ready = {}

    def get(days):
        if days not in ready:
            path = folder / f"{days}.db"
            engine = _test_engine(path)
            try:
                Base.metadata.create_all(engine)
                with Session(engine) as db:
                    db.add_all([User(username=name, password_hash=digest, role=name)
                                for name, digest in passwords.items()])
                    db.commit()
                    if days:
                        generate(db, days=days, seed=42, end_date=date(2026, 11, 6))
                ready[days] = path
            finally:
                engine.dispose()
        return ready[days]

    return get


def _build_client(path, template):
    engine = _test_engine(path)
    with closing(sqlite3.connect(template.as_uri() + "?mode=ro", uri=True)) as source, engine.connect() as dest:
        source.backup(dest.connection.driver_connection)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.state.session_factory = session_factory
    # 不用 with：避免触发 lifespan 对真实库执行迁移与播种
    client = TestClient(app)
    return client, engine


@pytest.fixture(scope="session")
def passwords():
    return {"admin": hash_password("Admin@123"), "viewer": hash_password("Viewer@123")}


@pytest.fixture()
def client_factory(tmp_path, templates):
    resources = []
    try:
        def build(days=0):
            client, engine = _build_client(tmp_path / f"test-{len(resources)}.db", templates(days))
            resources.append((client, engine))
            if days:
                client.headers.update(login_headers(client))
            return client, engine
        yield build
    finally:
        for client, engine in resources:
            client.close()
            engine.dispose()


@pytest.fixture()
def client(client_factory):
    return client_factory()[0]


@pytest.fixture()
def client_with_data(client_factory):
    return client_factory(14)


@pytest.fixture()
def client_with_long_data(client_factory):
    return client_factory(60)
