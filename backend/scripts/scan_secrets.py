"""在本地比较 .env 的已配置值并检查可疑的长字面量。只输出相对路径、行号和变量名。"""
import argparse
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".venv", ".git", "node_modules", ".pip-cache", ".npm-cache", ".run",
             "__pycache__", ".pytest_cache", ".hypothesis", ".ruff_cache", "dist"}
TEXT_EXT = {".py", ".md", ".txt", ".toml", ".ini", ".yml", ".yaml", ".json", ".conf",
            ".js", ".mjs", ".ts", ".vue", ".html", ".css", ".example", ".mako", ".cfg",
            ".csv", ".patch", ".sql", ".ps1", ".sh", ".cs", ".nsi"}
TEXT_NAMES = {"Dockerfile", "LICENSE", ".gitignore", ".gitattributes", ".dockerignore"}
LITERAL_RE = re.compile(
    r"""(?i)(api_key|apikey|secret|token|password)["']?\s*[:=]\s*["'][A-Za-z0-9_\-./+=]{20,}["']"""
)


def load_secrets(root):
    values = dotenv_values(root / ".env", encoding="utf-8-sig", interpolate=False)
    return {key: values[key] for key in ("JWT_SECRET", "LLM_API_KEY")
            if values.get(key)}


def _raise_io(exc):
    raise exc


def text_files(root):
    for directory, dirs, files in os.walk(root, onerror=_raise_io):
        folder = Path(directory)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (folder / d).is_symlink()
                         and not (folder == root and d == "data"))
        for name in sorted(files):
            path = folder / name
            if (name in TEXT_NAMES or path.suffix.lower() in TEXT_EXT) and not path.is_symlink():
                yield path


def scan(root, secrets):
    for path in text_files(root):
        rel = path.relative_to(root)
        with path.open(encoding="utf-8-sig") as source:
            for number, line in enumerate(source, 1):
                for name, value in secrets.items():
                    if value in line:
                        yield f"[泄漏] {rel}:{number} 含 .env 中的 {name} 值"
                for match in LITERAL_RE.finditer(line):
                    yield f"[候选] {rel}:{number} 疑似硬编码 {match.group(1)}"


def check_stream(stream, length, secrets, source, *, chunk_size=1024 * 1024):
    """精确比对 UTF-8 / UTF-16LE，包括跨读块的值。不要把实际值传给外部命令或写日志。"""
    needles = {name: (v.encode(), v.encode("utf-16-le")) for name, v in secrets.items() if v}
    overlap = max((len(b) for pair in needles.values() for b in pair), default=1) - 1
    tail, found = b"", set()
    while length:
        data = stream.read(min(length, chunk_size))
        if not data:
            raise EOFError("待检查的内容不完整")
        length -= len(data)
        block = tail + data
        for name, pair in needles.items():
            if name not in found and any(value in block for value in pair):
                found.add(name)
                yield f"[泄漏] {source} 含 .env 中的 {name} 值"
        tail = block[-overlap:] if overlap else b""


def scan_history(root, secrets):
    """扫描本地全部可达引用。仅报告对象编号，不展开历史文件名和内容。"""
    objects = subprocess.check_output(
        ["git", "rev-list", "--objects", "--all", "--no-object-names"], cwd=root,
    ).splitlines()
    with subprocess.Popen(["git", "cat-file", "--batch"], cwd=root,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as git:
        try:
            for oid in objects:
                git.stdin.write(oid + b"\n")
                git.stdin.flush()
                info = git.stdout.readline().split()
                if len(info) != 3 or info[0] != oid:
                    raise RuntimeError("Git 对象不可读，历史扫描未完成")
                yield from check_stream(git.stdout, int(info[2]), secrets, "Git " + oid.decode("ascii"))
                if git.stdout.read(1) != b"\n":
                    raise RuntimeError("Git 对象不完整，历史扫描未完成")
        finally:
            git.stdin.close()
        if git.wait():
            raise RuntimeError("Git 历史扫描失败")


def scan_build(path, secrets):
    """只扫描显式指定的构建目录或 ZIP，不解压、不读取运行中的用户工作区。"""
    if path.is_symlink() or path.is_junction() or "portabledata" in {s.lower() for s in path.resolve().parts}:
        raise ValueError("请提供真实的构建目录或 ZIP")
    if path.is_file() and path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            for index, item in enumerate(archive.infolist(), 1):
                if not item.is_dir():
                    with archive.open(item) as member:
                        yield from check_stream(member, item.file_size, secrets, f"ZIP 条目 #{index}")
        return
    if not path.is_dir():
        raise ValueError("未找到指定的构建目录或 ZIP")
    if not any(path.iterdir()):
        raise ValueError("构建目录为空，未完成扫描")
    for folder, dirs, files in path.walk(on_error=_raise_io):
        for name in [*dirs, *files]:
            item = folder / name
            if item.is_symlink() or item.is_junction() or name.lower() == "portabledata":
                raise ValueError("目录包含外部链接或用户工作区，请检查干净的构建副本")
        for name in files:
            item = folder / name
            with item.open("rb") as stream:
                yield from check_stream(stream, item.stat().st_size, secrets, item.relative_to(path))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--history", action="store_true", help="在本地 Git 所有可达对象中精确匹配已配置值")
    cli.add_argument("--build", action="append", type=Path, default=[], help="额外精确检查干净的构建目录或 ZIP")
    args = cli.parse_args()
    secrets = load_secrets(ROOT)
    findings = list(scan(ROOT, secrets))
    if args.history or args.build:
        if not secrets:
            cli.error("没有可供精确比对的非空配置值，未完成附加扫描")
        if args.history:
            findings.extend(scan_history(ROOT, secrets))
        for path in args.build:
            findings.extend(scan_build(path, secrets))
    if findings:
        print("\n".join(findings))
        sys.exit(f"共 {len(findings)} 项，需人工确认")
    print(f"[PASS] 未命中已配置的 {len(secrets)} 个密钥或可疑长字面量")


if __name__ == "__main__":
    main()
