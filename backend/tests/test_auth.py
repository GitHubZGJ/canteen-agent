"""认证接口测试：负向用例同时断言状态码、业务码与 msg，避免假通过。"""
import asyncio
import secrets
import sys
from unittest.mock import patch

import jwt
import pytest
from hypothesis import given
from hypothesis import settings as property_settings
from hypothesis import strategies as st
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.database import Base
from app.core.exceptions import ERR_BAD_CREDENTIALS, BizException
from app.core.security import create_token, decode_token
from app.main import app, lifespan
from app.models import User
from app.services import auth_service
from scripts import set_password


def test_demo_accounts_require_explicit_opt_in(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path.as_posix()}/seed.db")
    factory = sessionmaker(engine)
    monkeypatch.setattr("app.main.run_migrations", lambda: Base.metadata.create_all(engine))
    monkeypatch.setattr("app.main.SessionLocal", factory)
    monkeypatch.setattr(settings, "jwt_secret", "t" * 32)

    async def start_once():
        async with lifespan(app):
            with factory() as db:
                return db.scalar(select(func.count(User.id)))

    try:
        monkeypatch.setattr(settings, "seed_demo_users", False)
        assert asyncio.run(start_once()) == 0
        monkeypatch.setattr(settings, "seed_demo_users", True)
        assert asyncio.run(start_once()) == 3
        assert asyncio.run(start_once()) == 3
        monkeypatch.setattr(settings, "jwt_secret", "")
        with pytest.raises(ValueError, match="JWT_SECRET"):
            asyncio.run(start_once())
    finally:
        engine.dispose()


def login(client, username, password):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def test_login_ok(client):
    resp = login(client, "admin", "Admin@123")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["token"]
    assert body["data"]["user"]["role"] == "admin"


def test_login_wrong_password(client):
    resp = login(client, "admin", "wrong-pass")
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == 3001
    assert body["msg"] == "用户名或密码错误"


def test_login_unknown_user_same_msg(client):
    resp = login(client, "nobody", "whatever")
    assert resp.status_code == 400
    assert resp.json()["code"] == 3001
    assert resp.json()["msg"] == "用户名或密码错误"


def test_login_missing_field(client):
    resp = client.post("/api/auth/login", json={"username": "admin"})
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == 1001
    assert "参数校验失败" in body["msg"]


def test_me_requires_token(client):
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401
    body = resp.json()
    assert body["code"] == 2001
    assert body["msg"] == "未登录或缺少 token"


def test_me_bad_token(client):
    resp = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert resp.status_code == 401
    assert resp.json()["code"] == 2001


def test_me_ok(client):
    token = login(client, "admin", "Admin@123").json()["data"]["token"]
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["username"] == "admin"


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "ok"


def test_password_cli_revokes_only_its_accounts_existing_tokens(client_factory):
    client, engine = client_factory()
    admin = login(client, "admin", "Admin@123").json()["data"]["token"]
    viewer = login(client, "viewer", "Viewer@123").json()["data"]["token"]
    new_password = secrets.token_urlsafe(24)
    with (patch.object(set_password, "SessionLocal", sessionmaker(engine)),
          patch.object(sys, "argv", ["set_password.py", "admin"]),
          patch.object(set_password.getpass, "getpass", return_value=new_password)):
        set_password.main()
    current = login(client, "admin", new_password).json()["data"]["token"]
    assert login(client, "admin", "Admin@123").json()["code"] == 3001
    for token, expected in ((admin, 401), (viewer, 200), (current, 200)):
        result = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert result.status_code == expected
    assert decode_token(current)["sv"] == decode_token(admin)["sv"] + 1


@property_settings(max_examples=20, deadline=None)
@given(changes=st.lists(st.booleans(), min_size=1, max_size=6))
def test_session_version_advances_only_on_committed_password_changes(changes):
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add(User(id=1, username="local", password_hash="initial", session_version=0))
            db.commit()
            expected = 0
            for i, commit in enumerate(changes):
                db.execute(text("UPDATE user SET password_hash=:digest WHERE id=1"), {"digest": f"test-{i}"})
                db.commit() if commit else db.rollback()
                expected += int(commit)
                db.execute(text("UPDATE user SET password_hash=password_hash WHERE id=1"))
                db.commit()
                assert db.get(User, 1).session_version == expected
    finally:
        engine.dispose()


def test_pre_upgrade_token_expires_on_first_password_change(client_factory):
    client, engine = client_factory()
    payload = decode_token(create_token(1, "admin", 0))
    del payload["sv"]
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    headers = {"Authorization": f"Bearer {token}"}
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE user SET session_version=0 WHERE id=1")
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE user SET password_hash='changed' WHERE id=1")
    assert client.get("/api/auth/me", headers=headers).status_code == 401


@property_settings(max_examples=30, deadline=None)
@given(steps=st.lists(st.tuples(st.sampled_from(["a", "b"]), st.integers(0, 4), st.booleans()),
                      min_size=2, max_size=40))
def test_login_window_tracks_only_recent_account_failures(steps):
    now = 0
    limiter = auth_service.LoginAttempts(3, 6, clock=lambda: now)
    expected = {"a": [], "b": []}
    for account, elapsed, fail in steps:
        now += elapsed
        recent = expected[account] = [t for t in expected[account] if t > now - 6]
        if len(recent) >= 3:
            with pytest.raises(BizException) as caught, limiter.reserve(account):
                pytest.fail("限流后不应继续验密")
            assert caught.value.http_status == 429
        elif fail:
            with pytest.raises(BizException) as caught, limiter.reserve(account):
                raise BizException(ERR_BAD_CREDENTIALS, "模拟失败")
            assert caught.value.code == ERR_BAD_CREDENTIALS
            recent.append(now)
        else:
            with limiter.reserve(account):
                pass


def test_login_limit_reserves_concurrent_slots_and_bounds_memory(client, monkeypatch):
    now = 0
    limiter = auth_service.LoginAttempts(1, 60, capacity=5, clock=lambda: now)
    monkeypatch.setattr(auth_service, "attempts", limiter)
    with limiter.reserve("admin"):
        response = login(client, "admin", "Admin@123")
        assert response.status_code == 429 and response.json()["code"] == 3002
    assert login(client, "admin", "Admin@123").status_code == 200
    for i in range(12):
        with pytest.raises(BizException), limiter.reserve(str(i)):
            raise BizException(ERR_BAD_CREDENTIALS, "模拟失败")
    assert len(limiter.recent) == 5
    assert list(limiter.recent) == [str(i) for i in range(5)]
    with pytest.raises(BizException) as saturated, limiter.reserve("new"):
        pytest.fail("容量已满时不能提前淘汰限流记录")
    assert saturated.value.http_status == 429
    now += 60
    with pytest.raises(RuntimeError), limiter.reserve("unexpected"):
        raise RuntimeError()
    assert "unexpected" not in limiter.recent
