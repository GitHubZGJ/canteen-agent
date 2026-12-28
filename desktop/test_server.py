"""桌面工作区文件、环境及 ASGI 来源校验的可生成回归用例。"""
import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from desktop.build import validate_package_entry
from desktop.server import DesktopOnly, configure, workspace

AUTHORITY = "127.0.0.1:37231"
KEY = "fixture-" + "a" * 42
HEADERS = [(b"host", AUTHORITY.encode()), (b"origin", b"http://" + AUTHORITY.encode()),
           (b"x-canteen-desktop", KEY.encode())]


def request(headers):
    sent = []

    async def service(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"event: part\n", "more_body": True})
        await send({"type": "http.response.body", "body": b"data: done\n\n"})

    async def capture(message):
        sent.append(message)

    app = DesktopOnly(service, AUTHORITY, KEY)
    asyncio.run(app({"type": "http", "headers": headers, "path": "/api/agent"}, None, capture))
    return sent


@given(st.integers(min_value=0, max_value=2), st.binary(max_size=120), st.booleans())
@settings(max_examples=40, deadline=None)
def test_nonmatching_and_duplicate_headers_never_reach_app(index, value, reverse):
    headers = HEADERS.copy()
    name, allowed = headers.pop(index)
    if value == allowed:
        value += b"!"
    wrong = (name, value)
    for extra in ([wrong], [wrong, (name, allowed)], [(name, allowed), (name, allowed)]):
        parts = headers + extra
        response = request(parts[::-1] if reverse else parts)
        assert [m.get("status") for m in response] == [403, None]
        assert response[1]["body"] == b""


@pytest.mark.parametrize("missing", [0, 2])
def test_host_and_window_key_are_required(missing):
    assert request(HEADERS[:missing] + HEADERS[missing + 1:])[0]["status"] == 403


@given(st.permutations(HEADERS), st.booleans())
def test_native_navigation_and_same_origin_preserve_stream(headers, use_origin):
    result = request([(k, v) for k, v in headers if k != b"origin" or use_origin])
    assert result[0]["status"] == 200
    options = dict(result[0]["headers"])
    assert options[b"cache-control"] == b"no-store" and options[b"x-frame-options"] == b"DENY"
    assert b"frame-ancestors 'none'" in options[b"content-security-policy"]
    assert [m["body"] for m in result[1:]] == [b"event: part\n", b"data: done\n\n"]
    assert result[1]["more_body"]


@given(st.binary(max_size=4096), st.binary(max_size=4096))
@settings(max_examples=15, deadline=None)
def test_opening_and_reopening_preserve_both_workspaces(initial, current):
    with TemporaryDirectory() as root:
        home = Path(root) / "中文 空格"
        sample = Path(root) / "sample.db"
        sample.write_bytes(initial)
        demo = workspace(home, "demo", sample)
        private = workspace(home, "personal", sample)
        assert demo.read_bytes() == initial and not private.exists()
        demo.write_bytes(current)
        private.write_bytes(current + b"private")
        assert workspace(home, "demo", sample).read_bytes() == current
        assert workspace(home, "personal", sample).read_bytes() == current + b"private"
        assert sample.read_bytes() == initial


@given(st.binary(max_size=512))
@settings(max_examples=12, deadline=None)
def test_interrupted_first_copy_is_retryable(data):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        sample = root / "sample.db"
        sample.write_bytes(data)

        def partial(source, target):
            target.write_bytes(data[:len(data) // 2])
            raise OSError("copy interrupted")

        with patch("desktop.server.shutil.copyfile", partial), pytest.raises(OSError):
            workspace(root, "demo", sample)
        assert not list(root.rglob("canteen.db"))
        assert not list(root.rglob("*.part"))
        assert workspace(root, "demo", sample).read_bytes() == data


@given(st.text(max_size=48).filter(lambda s: s not in ("demo", "personal")))
@settings(max_examples=30, deadline=None)
def test_unknown_workspace_is_never_a_path(profile):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        with pytest.raises(ValueError):
            workspace(root, profile, root / "sample.db")
        assert not list(root.iterdir())


def test_new_process_settings_drop_inherited_credentials_and_rotate_signing_key(tmp_path):
    names = ["DATABASE_URL", "LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "JWT_SECRET", "CANTEEN_ENV_FILE"]
    with patch.dict(os.environ, dict.fromkeys(names, "inherited")):
        path = tmp_path / "测试 01" / "canteen.db"
        configure(path)
        assert os.environ["DATABASE_URL"] == "sqlite:///" + path.as_posix()
        assert os.environ["CANTEEN_ENV_FILE"] == os.devnull
        first = os.environ["JWT_SECRET"]
        assert len(first) >= 32 and all(os.environ[name] == "" for name in names[1:4])
        configure(path)
        assert first != os.environ["JWT_SECRET"]


@given(invalid=st.sampled_from([
    {"url": "http://example.invalid", "key": "fixture", "name": "model"},
    {"url": "https://example.invalid", "key": "wrong format", "name": "model"},
    {"url": "https://example.invalid", "key": "不合法", "name": "model"},
    {"url": "https://example.invalid", "key": "fixture", "name": " "},
    {"url": "https://example.invalid", "key": None, "name": "model"},
    {}, [], "malformed",
]))
@settings(deadline=None)
def test_invalid_saved_model_keeps_the_workspace_offline_without_exporting_secrets(invalid):
    with patch.dict(os.environ), TemporaryDirectory() as tmp:
        path = Path(tmp) / "unused.db"
        configure(path)
        from app.core.config import settings as config

        valid = {"url": "http://127.0.0.1:1234/v1", "name": "model", "key": "fixture"}
        with patch.object(config, "llm_api_key", ""), patch.object(config, "llm_model", ""), \
                patch.object(config, "llm_base_url", ""):
            assert configure(path, valid)
            assert config.llm_enabled and config.llm_api_key == valid["key"]
            assert not os.environ["LLM_API_KEY"]
            assert not configure(path, invalid)
            assert not config.llm_enabled and not config.llm_api_key
            assert not os.environ["LLM_API_KEY"] and not path.exists()


@given(name=st.sampled_from([".env", ".env.test", "MODEL.DAT", "private.pem", "cert.PFX", "private.KEY",
                             "client.p12", "client.jks", "client.ppk", "client.p8", "store.keystore",
                             "personal.DB", "copy.db-wal", "copy.db-shm", "portabledata", "copy.snapshot"]))
def test_package_rejects_credentials_and_workspace_data(name):
    app = Path("build")
    with pytest.raises(RuntimeError):
        validate_package_entry(app, app / "service" / name)


def test_only_public_certificate_bundle_and_stamped_database_are_package_candidates(tmp_path):
    public = tmp_path / "service/runtime/Lib/site-packages/certifi/cacert.pem"
    public.parent.mkdir(parents=True)
    public.write_bytes(b"public certificate")
    assert validate_package_entry(tmp_path, public) == public.relative_to(tmp_path)
    public.write_bytes(b"public certificate and PRIVATE KEY")
    with pytest.raises(RuntimeError):
        validate_package_entry(tmp_path, public)
    assert validate_package_entry(tmp_path, tmp_path / "service/sample.db") == Path("service/sample.db")
