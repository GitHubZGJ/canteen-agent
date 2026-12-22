"""统计 Python/TS/Vue/MJS/C#/NSIS 中重复出现的连续五行。可传入另一个工作树根目录。"""
import argparse
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCOPES = ("backend/app", "backend/scripts", "backend/tests", "frontend/src", "frontend/scripts", "desktop")
SUFFIXES = {".py", ".ts", ".vue", ".mjs", ".cs", ".nsi"}
MIN_LINES = 5


def sources(directory: Path):
    for folder, subdirs, files in directory.walk():
        subdirs[:] = [d for d in subdirs if d not in ("dist", "__pycache__", "node_modules")]
        for name in files:
            if Path(name).suffix in SUFFIXES:
                yield folder / name


def measure(root: Path) -> tuple[int, int, list[tuple[str, int, str, int, int]]]:
    first = {}
    runs = []
    seen_lines = seen_twice = 0
    for scope in SCOPES:
        for source in sorted(sources(root / scope)):
            path = source.relative_to(root).as_posix()
            lines = [(i, line.strip()) for i, line in enumerate(
                source.read_text(encoding="utf-8-sig").splitlines(), 1)
                if line.strip() and not line.lstrip().startswith(("#", "//", "<!--"))]
            seen_lines += len(lines)
            covered = set()
            groups = defaultdict(list)
            for i in range(len(lines) - MIN_LINES + 1):
                key = tuple(s for _, s in lines[i:i + MIN_LINES])
                prev = first.setdefault(key, (path, i, lines[i][0]))
                if prev[:2] != (path, i):
                    covered.update(range(i, i + MIN_LINES))
                    groups[(prev[0], i - prev[1])].append((i, prev[2]))
            seen_twice += len(covered)
            for (original, _), matches in groups.items():
                start = last = matches[0][0]
                origin = matches[0][1]
                for i, lineno in matches[1:]:
                    if i > last + 1:
                        runs.append((path, lines[start][0], original, origin, last - start + MIN_LINES))
                        start, origin = i, lineno
                    last = i
                runs.append((path, lines[start][0], original, origin, last - start + MIN_LINES))
    return seen_lines, seen_twice, sorted(runs, key=lambda r: -r[-1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=ROOT)
    args = parser.parse_args()
    total, duplicates, blocks = measure(args.root)
    print(f"lines={total} duplicate_lines={duplicates}")
    for path, line, original, src, length in blocks:
        print(f"{length:3} {path}:{line} = {original}:{src}")
