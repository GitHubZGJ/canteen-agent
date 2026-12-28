"""构建 Windows x64 桌面包。运行时只带锁定的后端包和显式列出的项目文件。"""
import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = ROOT / ".run" / "desktop-build"
CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
PYTHON = ("https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
          "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3")
WEBVIEW = (("https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.4022.49/"
           "microsoft.web.webview2.1.0.4022.49.nupkg"),
           "ee9de67e5bb9ef3a96c5689b2efc8188e2df160a0e79234c0404243782fde5fb")
NSIS = ("https://downloads.sourceforge.net/project/nsis/NSIS%203/3.13/nsis-3.13.zip",
        "ba63dffc4410ee89193e1cb5a41989991bd77c61068da17e3156d136b7b0b3d8")


def archive(reference):
    url, checksum = reference
    path = CACHE / "downloads" / url.rsplit("/", 1)[-1]
    path.parent.mkdir(exist_ok=True, parents=True)
    if not path.exists():
        with urllib.request.urlopen(url, timeout=120) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != checksum:
            raise ValueError(f"下载校验失败 {path.name}")
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
        raise ValueError(f"缓存校验失败 {path.name}")
    return zipfile.ZipFile(path)


def run(*args, cwd=ROOT):
    subprocess.run([str(arg) for arg in args], cwd=cwd, check=True)


def compile_cs(files, output, refs, *options):
    run(CSC, "/nologo", "/codepage:65001", "/platform:x64", "/optimize+", "/warnaserror+",
        "/out:" + str(output), *("/r:" + str(r) for r in refs), *options, *files)


def build_host(app):
    app.mkdir(parents=True, exist_ok=True)
    icon = CACHE / "CanteenDesk.ico"
    compile_cs([HERE / "artwork.cs"], CACHE / "artwork.exe", ["System.Drawing.dll"])
    run(CACHE / "artwork.exe", icon)
    with archive(WEBVIEW) as bundle:
        for part in ("Core", "WinForms"):
            name = f"Microsoft.Web.WebView2.{part}.dll"
            (app / name).write_bytes(bundle.read("lib/net462/" + name))
        (app / "WebView2Loader.dll").write_bytes(bundle.read("runtimes/win-x64/native/WebView2Loader.dll"))
        (app / "WebView2-LICENSE.txt").write_bytes(bundle.read("LICENSE.txt"))
    compile_cs(sorted((HERE / "host").glob("*.cs")), app / "膳见.exe",
               ["System.Drawing.dll", "System.Windows.Forms.dll", "System.Security.dll",
                "System.Web.Extensions.dll", app / "Microsoft.Web.WebView2.Core.dll",
                app / "Microsoft.Web.WebView2.WinForms.dll"], "/target:winexe", "/win32icon:" + str(icon))
    shutil.copyfile(ROOT / "LICENSE", app / "LICENSE.txt")


def runtime_distributions():
    def requirements(file):
        return [Requirement(s) for s in (ROOT / "backend" / file).read_text(encoding="utf8").splitlines()
                if s and s[0].isalpha()]

    pins = {canonicalize_name(r.name): str(r.specifier) for r in requirements("constraints.txt")}
    seen = set()
    pending = requirements("requirements.txt")
    while pending:
        req = pending.pop()
        if req.marker and not req.marker.evaluate():
            continue
        name = canonicalize_name(req.name)
        dist = distribution(req.name)
        if pins.get(name) != "==" + dist.version or not req.specifier.contains(dist.version):
            raise ValueError(f"安装版本不匹配 {name} {dist.version}，请先安装 requirements-dev.txt")
        if name in seen:
            continue
        seen.add(name)
        pending.extend(Requirement(item) for item in dist.requires or [])
        yield name, dist


def copy_packages(site):
    # RECORD 列表还包含 NumPy / SciPy 的旁加载 DLL。跳过开发依赖、测试与字节码。
    summary = {}
    for name, dist in runtime_distributions():
        summary[name] = dist.version
        for part in dist.files or []:
            if (part.is_absolute() or {"..", "tests", "__pycache__"}.intersection(part.parts)
                    or part.suffix in (".pyc", ".pyo") or part.name in
                    ("direct_url.json", "REQUESTED", "INSTALLER", "RECORD")):
                continue
            if part.hash is None or part.hash.mode != "sha256":
                raise ValueError(f"缺少发行文件校验值 {name}/{part}")
            path = Path(dist.locate_file(part))
            data = path.read_bytes()
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            if digest != part.hash.value:
                raise ValueError(f"本机发行文件已变更 {name}/{part}")
            dest = site / part
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
    (site.parent.parent / "packages.json").write_text(
        json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf8")
    print(f"已校验并复制 {len(summary)} 个运行依赖", flush=True)


def copy_backend(service):
    for area in ("app", "alembic"):
        for src in (ROOT / "backend" / area).rglob("*"):
            if src.suffix not in (".py", ".csv", ".mako") or "__pycache__" in src.parts or not src.is_file():
                continue
            dest = service / src.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    shutil.copyfile(ROOT / "backend/alembic.ini", service / "backend/alembic.ini")
    (service / "desktop").mkdir(exist_ok=True)
    shutil.copyfile(HERE / "server.py", service / "desktop/server.py")


def build_service(app):
    service = app / "service"
    runtime = service / "runtime"
    if runtime.exists() or (service / "sample.db").exists():
        raise RuntimeError("桌面服务输出中已有运行库或数据库，请在新目录构建")
    runtime.mkdir(parents=True)
    with archive(PYTHON) as bundle:
        bundle.extractall(runtime)
    (runtime / "python312._pth").write_text("python312.zip\n.\nLib/site-packages\n../backend\n", encoding="ascii")
    copy_packages(runtime / "Lib/site-packages")
    copy_backend(service)
    # 随包运行库只读，使用同一嵌入解释器预编译。相对路径避免字节码包含构建机目录。
    run(runtime / "python.exe", "-I", "-B", "-X", "utf8", "-m", "compileall", "-q",
        "--invalidation-mode", "unchecked-hash", "runtime/Lib/site-packages", cwd=service)
    sample = service / "sample.db"
    run(runtime / "python.exe", "-I", "-B", "-X", "utf8", service / "desktop/server.py",
        "--prepare-sample", sample, cwd=service)
    # 单独执行打包步骤时也只接受本次构建生成的、没有账号的模拟库。
    sample_stamp(app).write_text(sha256(sample), encoding="ascii")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sample_stamp(app):
    identity = hashlib.sha256(str(app).casefold().encode("utf8")).hexdigest()
    return CACHE / (identity + ".sample.sha256")


def build_ui(app):
    web = app / "service/www"
    if web.exists() and any(web.iterdir()):
        raise RuntimeError("桌面前端目标非空，请用 --out 指定新目录，避免把过期资源打入安装包")
    run("npm.cmd", "run", "build", "--", "--mode", "desktop", "--outDir", web, cwd=ROOT / "frontend")
    shutil.copyfile(ROOT / "frontend/src/desktop/OFL.txt", web / "Figtree-OFL.txt")


def validate_package_entry(app, file):
    rel = file.relative_to(app)
    name = file.name.lower()
    suffix = file.suffix.lower()
    sensitive = (name.startswith(".env") or name in {"model.dat", "portabledata"}
                 or suffix in {".key", ".pfx", ".p12", ".jks", ".p8", ".ppk", ".keystore"})
    is_data = (suffix in {".db", ".sqlite", ".sqlite3", ".log", ".snapshot", ".part"}
               or suffix.startswith((".db-", ".sqlite-", ".sqlite3-")))
    if file.is_symlink() or file.is_junction() or sensitive or (is_data and rel.as_posix() != "service/sample.db"):
        raise RuntimeError(f"禁止打包 {rel}")
    # certifi 公共根证书随运行时分发，私钥和混合证书文件禁止进入安装包。
    if suffix == ".pem" and (rel.as_posix() != "service/runtime/Lib/site-packages/certifi/cacert.pem"
                             or b"PRIVATE KEY" in file.read_bytes()):
        raise RuntimeError(f"禁止打包 {rel}")
    return rel


def installer(app):
    if not (app / "膳见.exe").is_file() or not (app / "service/www/index.html").is_file():
        raise RuntimeError("缺少窗口或前端构建产物")
    stamp = sample_stamp(app)
    if not stamp.exists() or stamp.read_text(encoding="ascii") != sha256(app / "service/sample.db"):
        raise RuntimeError("缺少生成记录或模拟库已变化，拒绝把未知数据打入安装包")
    if (app / "PortableData").exists():
        raise RuntimeError("便携数据不允许打入安装包，请改用新的输出目录")
    allowed_root = {"膳见.exe", "service", "LICENSE.txt", "WebView2-LICENSE.txt",
                    "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll"}
    if any(p.name not in allowed_root for p in app.iterdir()):
        raise RuntimeError("打包目录混入非交付文件，请换一个新的输出目录")
    # 卸载只移除本次安装清单，不递归删除用户新建的内容。
    entries = []
    for file in sorted(app.rglob("*"), key=lambda f: -len(f.parts)):
        rel = validate_package_entry(app, file)
        path = str(rel).replace("$", "$$")
        entries.append(('RMDir' if file.is_dir() else 'Delete') + ' "$INSTDIR\\' + path + '"')
    remove = CACHE / "uninstall-files.nsh"
    remove.write_text("\n".join(entries) + "\n", encoding="utf-8-sig")
    with archive(NSIS) as nsis:
        nsis.extractall(CACHE / "tools")
    output = app.parent / "膳见-安装程序.exe"
    run(CACHE / "tools/nsis-3.13/makensis.exe", "/INPUTCHARSET", "UTF8", "/V2",
        "/DAPP=" + str(app), "/DOUTPUT=" + str(output), "/DICON=" + str(CACHE / "CanteenDesk.ico"),
        "/DREMOVE_LIST=" + str(remove), HERE / "installer.nsi")
    digest = sha256(output)
    (app.parent / "SHA256.txt").write_text(digest + "  " + output.name + "\n", encoding="utf8")
    print(output, output.stat().st_size, digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step", choices=["host", "service", "web", "package", "all"], default="all")
    parser.add_argument("--out", type=Path, default=HERE / "dist")
    args = parser.parse_args()
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        parser.error("请使用 Windows x64 和项目 Python 3.12 运行")
    app = args.out.resolve() / "CanteenDesk"
    if args.step == "all" and app.exists():
        parser.error("目标目录已存在。为避免混入旧文件，请使用 --out 指定新目录。")
    CACHE.mkdir(parents=True, exist_ok=True)
    for step, build in [("host", build_host), ("service", build_service), ("web", build_ui), ("package", installer)]:
        if args.step in (step, "all"):
            print("构建", step, flush=True)
            build(app)


if __name__ == "__main__":
    main()
