"""离线校验会话生命周期、浏览器来源、入参以及受保护的上传边界。"""
import asyncio
import importlib
import pkgutil
import secrets
from contextlib import ExitStack
from unittest.mock import patch

import pytest
from fastapi.routing import APIRoute
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import modules
from app.api.modules.data import GenerateIn
from app.core.config import Settings
from app.core.config import settings as config
from app.core.deps import get_current_user, require_manager
from app.core.exceptions import BizException
from app.core.request_limits import RequestLimits
from app.core.security import (
    SessionProof,
    create_token,
    hash_password,
    session_fingerprint,
)
from app.core.web_session import COOKIE
from app.models import OperationLog, RevokedSession, Suggestion, User
from app.schemas.auth import LoginRequest
from app.schemas.runs import ForecastRequest, OptimizationRequest
from app.schemas.suggestions import ReviewIn, SuggestionCreate
from app.services import auth_service
from app.services.seed import DEFAULT_USERS
from scripts.verification import login_headers


def credentials():
    name, password, _ = DEFAULT_USERS[0]
    return {"username": name, "password": password}


def web_headers(base, context=None):
    headers = {"X-Canteen-Client": "web", "Origin": base}
    if context is not None:
        headers["X-Canteen-Context"] = context
    return headers


def test_router_access_contract_covers_all_registered_operations():
    def dependencies(dep):
        yield dep.call
        for child in dep.dependencies:
            yield from dependencies(child)

    public, writes, guarded = set(), set(), set()
    for mod in pkgutil.iter_modules(modules.__path__):
        module = importlib.import_module(f"app.api.modules.{mod.name}")
        for route in getattr(getattr(module, "router", None), "routes", []):
            if not isinstance(route, APIRoute):
                continue
            deps = set(dependencies(route.dependant))
            for method in route.methods:
                if get_current_user not in deps:
                    public.add((method, route.path))
                elif method not in {"GET", "HEAD"} and require_manager not in deps:
                    writes.add((method, route.path))
                if require_manager in deps:
                    guarded.add(route.path)
    assert public == {("GET", "/api/health"), ("POST", "/api/auth/login")}
    assert writes == {("POST", "/api/auth/logout"), ("POST", "/api/agent/sessions"),
                      ("POST", "/api/agent/sessions/{session_id}/messages")}
    assert guarded >= {"/api/data/generate", "/api/data/import", "/api/data/orders/time",
                       "/api/forecast/runs", "/api/optimization/runs", "/api/reports/weekly"}


def test_switching_off_demo_mode_blocks_existing_login_and_issued_session(client_factory, monkeypatch):
    client, engine = client_factory()
    prior = login_headers(client)
    monkeypatch.setattr(config, "seed_demo_users", False)
    assert client.get("/api/auth/me", headers=prior).status_code == 401
    disabled = client.post("/api/auth/login", json=credentials())
    bad = client.post("/api/auth/login", json={**credentials(), "password": "wrong"})
    assert disabled.status_code == bad.status_code == 400 and disabled.json() == bad.json()
    changed = secrets.token_urlsafe(24)
    with Session(engine) as db:
        user = db.get(User, 1)
        user.password_hash = hash_password(changed)
        db.commit()
    assert client.post("/api/auth/login", json={**credentials(), "password": changed}).status_code == 200
    assert client.get("/api/auth/me", headers=prior).status_code == 401


@pytest.mark.parametrize("base,secure", [("https://example.test", True), ("http://127.0.0.1:5173", False)])
def test_browser_cookie_only_same_origin_bound_and_revoked(client, base, secure):
    client.base_url = base
    response = client.post("/api/auth/login", json=credentials(), headers=web_headers(base))
    assert response.status_code == 200
    result = response.json()["data"]
    assert "token" not in result and response.headers["cache-control"] == "no-store"
    cookie = next(c for c in client.cookies.jar if c.name == COOKIE)
    assert cookie.secure is secure and cookie.path == "/api/" and not cookie.domain_specified
    assert cookie.has_nonstandard_attr("HttpOnly") and cookie.get_nonstandard_attr("SameSite") == "strict"
    me = client.get("/api/auth/me", headers=web_headers(base))
    assert me.json()["data"]["context"] == result["context"] and me.headers["cache-control"] == "no-store"
    headers = web_headers(base, result["context"])
    assert client.get("/api/agent/sessions", headers=headers).status_code == 200
    assert client.get("/api/agent/sessions").status_code == 401
    assert client.post("/api/auth/logout", headers=web_headers(base)).status_code == 401
    assert client.post("/api/auth/logout", headers={**headers, "Origin": "https://other.test"}).status_code == 403
    assert client.post("/api/auth/logout", headers={**headers, "Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.post("/api/auth/logout", headers={**headers, "Authorization": "Bearer unused"}).status_code == 403
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert COOKIE not in client.cookies
    assert client.get("/api/auth/me", headers=web_headers(base)).status_code == 401


def test_stale_browser_context_cannot_write_after_another_tab_signs_in(client):
    base = "https://canteen.test"
    client.base_url = base
    first, second = [client.post("/api/auth/login", json=credentials(), headers=web_headers(base)).json()["data"]
                     for _ in range(2)]
    assert first["context"] != second["context"]
    stale, fresh = (web_headers(base, u["context"]) for u in (first, second))
    assert client.post("/api/agent/sessions", json={}, headers=stale).status_code == 401
    assert client.get("/api/agent/sessions", headers=fresh).json()["data"] == []
    assert client.post("/api/agent/sessions", json={}, headers=fresh).status_code == 200


def test_invalid_origin_is_rejected_before_authentication(client):
    with patch.object(auth_service, "authenticate", side_effect=AssertionError("不应触发验密")):
        for origin in ("http://testserver", "https://other.test", "null", None):
            headers = {"X-Canteen-Client": "web"}
            if origin:
                headers["Origin"] = origin
            response = client.post("/api/auth/login", json=credentials(), headers=headers)
            assert response.status_code == 403 and "set-cookie" not in response.headers


@settings(max_examples=7, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(events=st.lists(st.integers(0, 3), min_size=1, max_size=8))
def test_only_logged_out_sessions_are_revoked_across_connections(client_factory, events):
    client, engine = client_factory()
    with Session(engine) as db:
        user = db.get(User, 1)
        tokens = [create_token(user.id, user.role, user.session_version) for _ in range(4)]
        db.add(RevokedSession(fingerprint="expired", expires_at=1))
        db.commit()
    assert len(set(tokens)) == len(tokens)
    sessions = [{"Authorization": "Bearer " + t} for t in tokens]
    revoked = set()
    for index in events:
        status = client.post("/api/auth/logout", headers=sessions[index]).status_code
        assert status == (401 if index in revoked else 200)
        revoked.add(index)
    engine.dispose()
    for index, headers in enumerate(sessions):
        assert client.get("/api/auth/me", headers=headers).status_code == (401 if index in revoked else 200)
    with Session(engine) as db:
        fingerprints = set(db.scalars(select(RevokedSession.fingerprint)))
        assert fingerprints == {session_fingerprint(tokens[i]) for i in revoked}
        assert fingerprints.isdisjoint(tokens)


def test_role_changes_and_expiration_invalidate_active_context(client_factory):
    client, engine = client_factory()
    prior = login_headers(client)
    with Session(engine) as db:
        db.get(User, 1).role = "viewer"
        db.commit()
        assert auth_service.active_user(db, 1, SessionProof("expired", 1, False)) is None
    assert client.get("/api/auth/me", headers=prior).status_code == 401
    fresh = login_headers(client)
    assert client.get("/api/auth/me", headers=fresh).json()["data"]["role"] == "viewer"
    assert client.post("/api/data/generate", json={}, headers=fresh).status_code == 403


@settings(max_examples=12)
@given(capacity=st.integers(1, 10), advance=st.integers(0, 1000))
def test_pending_login_slots_cannot_be_evicted_even_when_the_clock_advances(capacity, advance):
    now = 0
    limiter = auth_service.LoginAttempts(limit=1, window=30, capacity=capacity, clock=lambda: now)
    with ExitStack() as stack:
        for key in range(capacity):
            stack.enter_context(limiter.reserve(key))
        now += advance
        for key in (0, capacity):
            with pytest.raises(BizException) as exc, limiter.reserve(key):
                pytest.fail("在途登录配额不能被回收")
            assert exc.value.http_status == 429
    assert not limiter.pending and not limiter.recent
    with limiter.reserve("next"):
        assert len(limiter.pending) == 1


@given(value=st.sampled_from(["yes", "false", "on", "1", "0", -1, 0, 1, 0.0, 1.0, [], {}, None]))
def test_write_switches_accept_only_boolean_json(value):
    for model, key in [(GenerateIn, "reset"), (ReviewIn, "approve")]:
        with pytest.raises(ValidationError):
            model.model_validate({key: value})
        for boolean in (True, False):
            assert model.model_validate({key: boolean}).model_dump()[key] is boolean


@given(value=st.sampled_from([True, False, "1", 1.0, -1, 0, 2**63, 2**90]))
def test_json_identifiers_are_positive_strict_signed_64_bit_integers(value):
    with pytest.raises(ValidationError):
        ForecastRequest(dish_id=value)
    with pytest.raises(ValidationError):
        OptimizationRequest(protected=[value])
    with pytest.raises(ValidationError):
        SuggestionCreate(title="测试草稿", run_id=value)


@settings(max_examples=20)
@given(password=st.text(alphabet="密碼🔑abc ", min_size=1, max_size=90))
def test_login_counts_utf8_bytes_and_never_silently_changes_password(password):
    if len(password.encode()) <= 72:
        form = LoginRequest(username="test", password=password)
        assert form.password == password and "password=" not in repr(form)
    else:
        with pytest.raises(ValidationError) as failure:
            LoginRequest(username="test", password=password)
        assert "input_value" not in str(failure.value)


def test_rejected_json_never_reaches_writes(client_factory):
    client, engine = client_factory()
    headers = {**login_headers(client), "Content-Type": "application/json"}
    for raw in (b'{"title":"first","title":"second"}', b'{"title":"   "}',
                b'{"title":"ok","content":{"n":1,"n":2}}', b'{"title":"ok","extra":1}',
                b'{"title":"\\ud800"}', b'{"title":"ok","content":{"value":1e999}}'):
        response = client.post("/api/suggestions", headers=headers, content=raw)
        assert response.status_code == 400 and response.json()["code"] == 1001
    with Session(engine) as db:
        assert db.scalar(select(Suggestion.id)) is None
        assert db.scalar(select(OperationLog.id)) is None


@pytest.mark.parametrize("value", [
    "http://example.invalid/v1", "https://name@host.invalid/v1", "https://host.invalid/v1?q=1",
    "https://host.invalid/#part", "https://host.invalid:0", "https://a.invalid\\host",
    "file:///local", "http://127.0.0.1.example.invalid", "https://host.invalid/\npath",
])
def test_unsafe_endpoints_fail_closed_before_a_provider_request(value):
    secret = secrets.token_urlsafe(36)
    with pytest.raises(ValidationError) as failure:
        Settings(_env_file=None, llm_api_key=secret, llm_base_url=value, llm_model="offline")
    assert secret not in str(failure.value) and value not in str(failure.value)


def test_local_models_and_https_are_preserved_and_settings_never_repr_credentials():
    key = secrets.token_urlsafe(36)
    for url in ("https://example.test/v1", "http://localhost:8080", "http://127.0.0.1:9876/v1", "http://[::1]/v1"):
        settings_ = Settings(_env_file=None, jwt_secret=key, llm_api_key=key, llm_base_url=url, llm_model="mock")
        assert settings_.llm_enabled and settings_.llm_base_url == url and key not in repr(settings_)
    with pytest.raises(ValidationError) as failure:
        Settings(_env_file=None, llm_api_key=key + "\n")
    assert key not in str(failure.value)


@settings(max_examples=18, deadline=None)
@given(size=st.integers(min_value=1, max_value=500), step=st.integers(min_value=1, max_value=32),
       declared=st.booleans(), upload=st.booleans())
def test_request_budget_holds_for_any_chunk_partition(size, step, declared, upload):
    budget = 100
    raw = b"x" * size if upload else b'{"a":"' + b"x" * size + b'"}'
    headers = [(b"content-type", b"multipart/form-data" if upload else b"application/json")]
    if declared:
        headers.append((b"content-length", str(len(raw)).encode()))
    scope = {"type": "http", "path": "/api/data/import" if upload else "/api/auth/login",
             "method": "POST", "headers": headers, "query_string": b""}
    sent, reads, seen = [], [], []

    async def receive():
        start = len(reads) * step
        reads.append(start)
        if start >= len(raw):
            return {"type": "http.disconnect"}
        return {"type": "http.request", "body": raw[start:start + step], "more_body": start + step < len(raw)}

    async def send(event):
        sent.append(event)

    async def downstream(_scope, read, _send):
        seen.append((await read())["body"])
        assert (await read())["type"] == "http.disconnect"

    with patch("app.core.request_limits.MAX_FORM_BYTES", budget), patch("app.core.request_limits.MAX_JSON_BYTES", budget):
        asyncio.run(RequestLimits(downstream)(scope, receive, send))
    if len(raw) > budget:
        assert not seen and sent[0]["status"] == 413
        assert len(reads) == (0 if declared else budget // step + 1)
    else:
        assert seen == [raw] and not sent


def test_unauthorized_multipart_never_invokes_the_parser(client):
    viewer = login_headers(client, "viewer")
    with patch("starlette.requests.Request.form", side_effect=AssertionError("不应解析文件")):
        for headers, status in (({}, 401), (viewer, 403)):
            r = client.post("/api/data/import", headers=headers, data={"kind": "orders"},
                            files={"file": ("f.csv", b"a,b")})
            assert r.status_code == status


@pytest.mark.parametrize("content_type", ["multipart/form-data", "multipart/form-data; boundary=invalid"])
def test_incomplete_forms_are_parameter_errors_before_business_processing(client, content_type):
    headers = {**login_headers(client), "Content-Type": content_type}
    with patch("app.services.data_service.import_csv", side_effect=AssertionError("不应写入不完整的表单")):
        result = client.post("/api/data/import", content=b"incomplete form", headers=headers)
        assert result.status_code == 400 and result.json()["code"] == 1001


def test_ambiguous_uploads_are_rejected_without_audit_or_business_changes(client_factory):
    client, engine = client_factory()
    headers = login_headers(client)
    f = ("file", ("test.csv", b"name,price\n"))
    for parts in [[f, f, ("kind", (None, "dishes"))], [f, ("kind", (None, "dishes")), ("kind", (None, "orders"))],
                  [f, ("kind", (None, "orders")), ("other", (None, "unused"))]]:
        response = client.post("/api/data/import", files=parts, headers=headers)
        assert response.status_code == 400 and response.json()["code"] == 1001
    with Session(engine) as db:
        assert db.scalar(select(OperationLog.id)) is None


@settings(max_examples=12)
@given(value=st.sampled_from([True, False, 0, 1704067200, "20260101", "0", "2026/01/01", "2026-02-30"]))
def test_write_dates_reject_implicit_timestamps_and_invalid_calendar_values(value):
    with pytest.raises(ValidationError):
        GenerateIn(end_date=value)
    with pytest.raises(ValidationError):
        ForecastRequest(start=value)


def test_query_dates_follow_the_same_calendar_contract_as_writes(client):
    headers = login_headers(client)
    paths = ("/api/dashboard/overview", "/api/analysis/portfolio", "/api/dishes")
    for path in paths:
        for key in ("start", "end"):
            for value in ("0", "1704067200", "2026-01-01T00:00:00", "2026-02-30"):
                response = client.get(path, params={key: value}, headers=headers)
                assert response.status_code == 400 and response.json()["code"] == 1001
        response = client.get(path, params={"start": "2026-01-01", "end": "2026-01-02"}, headers=headers)
        assert response.status_code == 200


def test_authentication_and_authorization_failures_leave_no_uploads_or_events(client_factory):
    client, engine = client_factory()
    viewer = login_headers(client, "viewer")
    for path, json_body in [("/api/optimization/runs", {}), ("/api/reports/weekly", {}),
                            ("/api/suggestions", {"title": "测试草稿"}), ("/api/data/generate", {"reset": True}),
                            ("/api/forecast/runs", {"dish_id": 1})]:
        assert client.post(path, json=json_body).status_code == 401
        assert client.post(path, json=json_body, headers=viewer).status_code == 403
    with Session(engine) as db:
        assert db.scalar(select(OperationLog.id)) is None
        assert db.scalar(select(Suggestion.id)) is None


def test_invalid_filter_lengths_and_identifiers_stop_before_analytics(client):
    headers = login_headers(client)
    with patch("app.services.dish_service.list_dishes", side_effect=AssertionError("不应开始分析")):
        for params in ({"stall_id": "0"}, {"stall_id": str(2**63)}, {"category": "菜" * 33},
                       {"keyword": "词" * 65}):
            assert client.get("/api/dishes", params=params, headers=headers).status_code == 400
    assert client.get("/api/suggestions", params={"status": "outside"}, headers=headers).status_code == 400


def test_logout_closes_an_already_waiting_assistant_turn(client_factory):
    from app.agent.engine import AgentEngine, TurnAccessChanged, current_actor
    from app.core.security import decode_token
    from app.models import AgentSession

    client, engine = client_factory()
    headers = login_headers(client)
    token = headers["Authorization"].split(" ", 1)[1]
    payload = decode_token(token)
    proof = SessionProof(session_fingerprint(token), payload["exp"], False)
    with Session(engine, expire_on_commit=False) as db:
        actor = db.get(User, int(payload["sub"]))
        session = AgentSession(user_id=actor.id, mode="llm")
        db.add(session)
        db.commit()
        identity = (actor.id, actor.session_version, actor.role)

        class LocalStub:
            def chat(self, messages, tools):
                assert messages and tools
                assert client.post("/api/auth/logout", headers=headers).status_code == 200
                return {"content": "过期结果不应保留", "tool_calls": []}

        turn = AgentEngine(db, session, actor, [], LocalStub(), proof=proof)
        events = list(turn.stream("经营情况"))
        assert [e["type"] for e in events] == ["mode", "error"]
        assert "重新登录" in events[-1]["message"]
        with pytest.raises(TurnAccessChanged):
            current_actor(db, identity, proof)
        assert turn.assistant is None


def test_validation_errors_do_not_echo_password_or_api_key(client):
    value = secrets.token_urlsafe(80)
    response = client.post("/api/auth/login", json={"username": "test", "password": value})
    assert response.status_code == 400 and value not in response.text
    assert "input_value" not in response.text


def test_repeated_authentication_headers_are_rejected(client):
    header = login_headers(client)["Authorization"]
    result = client.get("/api/auth/me", headers=[("Authorization", header), ("Authorization", header)])
    assert result.status_code == 401
