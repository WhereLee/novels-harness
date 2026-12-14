#!/usr/bin/env python3
"""Repo wiki 覆盖校验器。

把版本库树与 docs/wiki/manifest.csv、docs/wiki/pages/** 三方对账：
1) --rebuild：扫描 git ls-files，按规则重建 manifest（防止清单本身漏项）；
2) 默认校验：每个清单文件的页面存在、页面内嵌 sha256 与源文件一致、
   必备章节齐全、无占位符；输出统计并非零退出表示未覆盖。

规则与排除项是唯一口径，排除类别与计数会打印出来，禁止用清单自证范围。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIKI = ROOT / "docs" / "wiki"
MANIFEST = WIKI / "manifest.csv"
PAGES = WIKI / "pages"

# 纳入代码 wiki 的扩展名与特殊文件名。
EXT = {
    ".py", ".java", ".kt", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".sh",
    ".yml", ".yaml", ".toml", ".json", ".xml", ".html", ".css", ".sql",
    ".sse", ".properties",
}
SPECIAL = {"Dockerfile", ".gitignore", ".env.example", ".prettierrc", ".gitleaks.toml"}

# 明确排除（类别, 判定函数）；排除项会被计数并打印，防止范围缩水。
EXCLUDES = [
    ("docs", lambda p: p.startswith("docs/")),
    ("data", lambda p: p.startswith("data/")),
    ("frontend-dist", lambda p: p.startswith("web/dist/") or p.startswith("web-next/dist/")),
    ("e2e-artifacts", lambda p: p.startswith("web-next/test-results/")),
    ("dependency-lock", lambda p: p.endswith("package-lock.json")),
    ("binary-snapshot", lambda p: p.endswith(".png") or p.endswith(".svg")),
    ("static-asset", lambda p: p.endswith("robots.txt")),
    ("doc-markdown", lambda p: p.endswith(".md")),
    ("repo-meta", lambda p: p in {".qoder/repowiki/wiki_plan.yaml"}),
]

REQUIRED_SECTIONS = ("## 职责", "## 关键实现", "## 依赖与契约", "## 风险与边界")
PLACEHOLDER = re.compile(r"\bTODO\b|\bTBD\b|待补|\bxxx\b", re.IGNORECASE)


def git_files() -> list[str]:
    out = subprocess.check_output(
        ["git", "-C", str(ROOT), "-c", "core.quotepath=false", "ls-files"],
        text=True,
        encoding="utf-8",
    )
    return [line for line in out.splitlines() if line]


def classify(path: str) -> str | None:
    for category, match in EXCLUDES:
        if match(path):
            return f"!{category}"
    name = path.rsplit("/", 1)[-1]
    if name in SPECIAL:
        return "config"
    suffix = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if suffix in EXT:
        if path.startswith("tests/"):
            return "test"
        if "/src/test/" in path:
            return "test"
        if suffix in {".yml", ".yaml", ".toml", ".json", ".xml", ".sql", ".properties", ".sse"} \
                or name in SPECIAL:
            return "config"
        return "code"
    return None


def page_path(source: str) -> Path:
    return PAGES / (source + ".md")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rebuild(verbose: bool) -> None:
    rows: list[dict[str, str]] = []
    excluded: dict[str, int] = {}
    skipped: list[str] = []
    for path in git_files():
        kind = classify(path)
        if kind is None:
            skipped.append(path)
            continue
        if kind.startswith("!"):
            excluded[kind[1:]] = excluded.get(kind[1:], 0) + 1
            continue
        source = ROOT / path
        rows.append({
            "path": path,
            "sha256": sha256(source),
            "loc": str(sum(1 for _ in source.read_text(encoding="utf-8", errors="replace").splitlines())),
            "category": kind,
            "page": str(page_path(path).relative_to(WIKI)).replace("\\", "/"),
            "status": "",
        })
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    with MANIFEST.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["path", "sha256", "loc", "category", "page", "status"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"manifest: {len(rows)} files")
    for category, count in sorted(excluded.items()):
        print(f"excluded[{category}]: {count}")
    if skipped:
        print(f"excluded[unclassified]: {len(skipped)}")
        if verbose:
            for path in skipped:
                print(f"  unclassified: {path}")


def validate() -> int:
    if not MANIFEST.exists():
        print("manifest missing; run --rebuild first")
        return 2
    errors: list[str] = []
    done = 0
    with MANIFEST.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        source = ROOT / row["path"]
        page = WIKI / row["page"]
        if not source.exists():
            errors.append(f"source missing: {row['path']}")
            continue
        if not page.exists():
            errors.append(f"page missing: {row['page']}")
            continue
        current_sha = sha256(source)
        if current_sha != row["sha256"]:
            errors.append(
                f"source drifted: {row['path']}（源文件 sha 已变化，"
                "重跑 --rebuild 并重生成该页）"
            )
        text = page.read_text(encoding="utf-8")
        if f"sha256: {row['sha256']}" not in text:
            errors.append(f"sha mismatch: {row['page']} (rerun --rebuild or regenerate page)")
        for section in REQUIRED_SECTIONS:
            if section not in text:
                errors.append(f"section missing: {row['page']} -> {section}")
        if PLACEHOLDER.search(text):
            errors.append(f"placeholder detected: {row['page']}")
        done += 1
    total = len(rows)
    print(f"coverage: {done}/{total} pages valid")
    for error in errors[:40]:
        print(f"ERROR {error}")
    if len(errors) > 40:
        print(f"... {len(errors) - 40} more errors")
    return 0 if not errors and done == total else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    if args.rebuild:
        rebuild(args.verbose)
        return 0
    return validate()


if __name__ == "__main__":
    sys.exit(main())
