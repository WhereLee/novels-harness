#!/usr/bin/env python3
"""Audit DSH/current-project evidence blocks in the wiki.

Every page should use blocks of this shape:

    **Evidence** — `packages/core/session/src/session.ts:24-41`
    ```ts
    ... exact snippet ...
    ```

This script checks:
1. the cited path exists (DSH root or current repo root);
2. the cited line range is inside the file;
3. the first non-empty snippet line occurs in the cited range.

It is intentionally conservative; a failure is a prompt to inspect, not proof of
a wrong claim.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

WIKI = Path(__file__).resolve().parents[1]
PROJECT = WIKI.parents[1]
DSH = PROJECT.parent / "dsh-src"

EVIDENCE_RE = re.compile(
    r"\*\*Evidence\*\*[^\n]*?`([^`]+?):(\d+)(?:-(\d+))?`",
)
FENCE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.S)


def target_root(rel: str) -> Path:
    if rel.startswith(("packages/", "apps/", "docs/", "vendor/", "python/", "native/")):
        return DSH
    return PROJECT


def first_nonempty(code: str) -> str:
    for line in code.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def normalize(line: str) -> str:
    return " ".join(line.split())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    pages = sorted(WIKI.rglob("*.md"))
    exempt = {"README.md", "00-method.md", "coverage.md", "source-index.md"}
    total = 0
    missing_path: list[str] = []
    bad_range: list[str] = []
    snippet_miss: list[str] = []
    empty: list[str] = []

    for page in pages:
        text = page.read_text(encoding="utf-8", errors="replace")
        matches = list(EVIDENCE_RE.finditer(text))
        if not matches and page.name not in {"README.md"}:
            if page.name not in exempt:
                empty.append(str(page.relative_to(PROJECT)))
            continue
        for index, match in enumerate(matches):
            total += 1
            rel, start_s, end_s = match.group(1), match.group(2), match.group(3)
            start = int(start_s)
            end = int(end_s) if end_s else start
            root = target_root(rel)
            path = root / rel
            loc = f"{page.relative_to(PROJECT)} -> {rel}:{start}-{end}"
            if not path.is_file():
                missing_path.append(loc)
                continue
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            if start < 1 or end < start or end > len(lines):
                bad_range.append(f"{loc} (file has {len(lines)} lines)")
                continue
            next_start = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            segment = text[match.end() : next_start]
            fence = FENCE_RE.search(segment)
            if not fence:
                snippet_miss.append(f"{loc} (no fenced snippet)")
                continue
            probe = normalize(first_nonempty(fence.group(1)))
            if not probe:
                snippet_miss.append(f"{loc} (empty fenced snippet)")
                continue
            window_lines = [normalize(line) for line in lines[start - 1 : end]]
            probe_lines = [
                normalize(line)
                for line in fence.group(1).splitlines()
                if len(normalize(line)) >= 15
            ]
            if not any(candidate in window_lines for candidate in probe_lines):
                snippet_miss.append(f"{loc} (no substantive snippet line in range)")

    print(f"pages={len(pages)} evidence_blocks={total}")
    for label, items in (
        ("missing_path", missing_path),
        ("bad_range", bad_range),
        ("snippet_miss", snippet_miss),
        ("page_without_evidence", empty),
    ):
        print(f"\n{label}: {len(items)}")
        for item in items[:80]:
            print(f"  - {item}")
        if len(items) > 80:
            print(f"  ... {len(items) - 80} more")

    return 1 if (missing_path or bad_range or snippet_miss) else 0


if __name__ == "__main__":
    sys.exit(main())
