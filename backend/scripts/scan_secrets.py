"""在本地比较 .env 的已配置值并检查可疑的长字面量。只输出相对路径、行号和变量名。"""
import os
import re
import sys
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
            if values.get(key) and len(values[key]) >= 20}


def text_files(root):
    def fail(exc):
        raise exc

    for directory, dirs, files in os.walk(root, onerror=fail):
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


def main():
    secrets = load_secrets(ROOT)
    findings = list(scan(ROOT, secrets))
    if findings:
        print("\n".join(findings))
        sys.exit(f"共 {len(findings)} 项，需人工确认")
    print(f"[PASS] 未命中已配置的 {len(secrets)} 个密钥或可疑长字面量")


if __name__ == "__main__":
    main()
