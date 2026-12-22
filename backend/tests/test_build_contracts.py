"""GitHub 的三个构建回归。读真实清单与配置，在临时路径模拟不同发布布局。"""
import json
import os
import runpy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hypothesis import example, given, settings
from hypothesis import strategies as st
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"


@given(eol=st.sampled_from(["\n", "\r\n"]), trailing=st.booleans())
def test_http_client_and_multipart_are_independent_installable_requirements(eol, trailing):
    # c6a44603 曾把两个相邻的依赖拼成一条无法解析的安装要求。
    lines = (BACKEND / "requirements.txt").read_text(encoding="utf-8").splitlines()
    manifest = eol.join(lines) + (eol if trailing else "")
    direct = [Requirement(line) for line in manifest.splitlines() if line and not line.startswith(("#", "-"))]
    names = [canonicalize_name(req.name) for req in direct]
    assert names.count("httpx") == names.count("python-multipart") == 1
    constraints = (BACKEND / "constraints.txt").read_text(encoding="utf-8")
    pins = {canonicalize_name(name): ver for line in constraints.splitlines()
            if "==" in line and not line.startswith("#") for name, ver in [line.split("==", 1)]}
    for req in direct:
        assert pins[canonicalize_name(req.name)] in req.specifier


@settings(max_examples=14, deadline=None)
@given(parts=st.lists(st.text(alphabet="abcde0123项目_ ", min_size=1, max_size=12).map(str.strip).filter(bool),
                      min_size=1, max_size=3))
@example(parts=["app"])
@example(parts=["canteen-agent", "backend"])
def test_config_resolves_the_actual_deployment_directory(parts):
    # ac73a980 容器的工作目录可以叫 app，不能按仓库的 backend 文件夹名拼接。
    with TemporaryDirectory() as tmp, patch.dict(os.environ, {"CANTEEN_ENV_FILE": os.devnull}):
        folder = Path(tmp).resolve().joinpath(*parts)
        config = folder / "app/core/config.py"
        config.parent.mkdir(parents=True)
        config.write_bytes((BACKEND / "app/core/config.py").read_bytes())
        state = runpy.run_path(str(config))
        assert state["BACKEND_DIR"] == folder
        assert state["PROJECT_ROOT"] == folder.parent
        assert state["Settings"].model_config["env_file"] == folder.parent / ".env"


@given(cpu=st.sampled_from(["x64", "arm64"]), libc=st.sampled_from(["musl", "glibc"]),
       dependency=st.sampled_from(["rolldown", "lightningcss"]))
def test_linux_build_has_the_matching_native_binding_in_the_lockfile(cpu, libc, dependency):
    # a6a17c8e 缺少原生包时只在开发机跑 npm ci 会漏检。镜像构建另由 Compose 实跑。
    packages = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    parent = packages["node_modules/" + dependency]
    suffix = f"linux-{cpu}-{'musl' if libc == 'musl' else 'gnu'}"
    binding, = [name for name in parent["optionalDependencies"] if name.endswith(suffix)]
    artifact = packages["node_modules/" + binding]
    assert artifact["version"] == parent["optionalDependencies"][binding]
    assert "linux" in artifact["os"] and cpu in artifact["cpu"] and libc in artifact["libc"]
    assert artifact["integrity"] and artifact["optional"]
