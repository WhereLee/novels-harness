#!/usr/bin/env python3
"""Expand drifted wiki evidence ranges so first/last snippet lines are inside.

Line numbers drift as upstream files change. This tool finds each evidence
snippet's first and last substantive line in the cited file and widens the
range to include them when a nearby match exists. It never narrows a range.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

EVIDENCE_RE = re.compile(r"\*\*Evidence\*\*[^\n]*?`([^`]+?):(\d+)(?:-(\d+))?`")
FENCE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.S)
DSH_PREFIXES = (
    "packages/",
    "apps/",
    "docs/",
    "vendor/",
    "python/",
    "native/",
    "scripts/",
)
BAD_LINE = re.compile(r"^(\s*[{}()\[\]]*\s*|\s*//.*|\s*/\*.*|\s*\*.*)$")


def normalize(line: str) -> str:
    return " ".join(line.split())


def substantive(code: str) -> list[str]:
    probes = []
    for line in code.splitlines():
        text = normalize(line)
        if len(text) >= 8 and not BAD_LINE.match(text):
            probes.append(text)
    return probes


def locate(lines: list[str], probe: str, start: int, end: int) -> int | None:
    best: int | None = None
    best_distance = 10_000
    for index, line in enumerate(lines):
        if probe in normalize(line):
            position = index + 1
            distance = 0 if start <= position <= end else min(
                abs(position - start), abs(position - end)
            )
            if distance < best_distance:
                best, best_distance = position, distance
    if best is None or best_distance > 300:
        return None
    return best


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    dsh = root.parent / "dsh-src"
    changed = 0
    unresolved: list[str] = []
    for page in sorted((root / "docs" / "dsh-wiki").rglob("*.md")):
        text = page.read_text(encoding="utf-8", errors="replace")
        matches = list(EVIDENCE_RE.finditer(text))
        if not matches:
            continue
        replacements: list[tuple[int, int, str]] = []
        for index, match in enumerate(matches):
            rel, start_s, end_s = match.group(1), match.group(2), match.group(3)
            start = int(start_s)
            end = int(end_s) if end_s else start
            base = dsh if rel.startswith(DSH_PREFIXES) else root
            path = base / rel
            if not path.is_file():
                unresolved.append(f"{page.name}: {rel} (missing)")
                continue
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            next_start = (
                matches[index + 1].start() if index + 1 < len(matches) else len(text)
            )
            fence = FENCE_RE.search(text[match.end() : next_start])
            if fence is None:
                unresolved.append(f"{page.name}: {rel}:{start} (no fence)")
                continue
            probes = substantive(fence.group(1))
            if not probes:
                continue
            first = locate(lines, probes[0], start, end)
            last = locate(lines, probes[-1], start, end)
            if first is None or last is None:
                unresolved.append(
                    f"{page.name}: {rel}:{start}-{end} (probe not found)"
                )
                continue
            new_start = min(start, first)
            new_end = max(end, last)
            if new_start == start and new_end == end:
                continue
            old = match.group(0)
            new = old.replace(
                f"{rel}:{start}-{end}",
                f"{rel}:{new_start}-{new_end}",
            ).replace(f"{rel}:{start}`", f"{rel}:{new_start}-{new_end}`")
            replacements.append((match.start(), match.end(), new))
            changed += 1
        if replacements:
            for start_offset, end_offset, new in reversed(replacements):
                text = text[:start_offset] + new + text[end_offset:]
            page.write_text(text, encoding="utf-8")
    print(f"changed={changed} unresolved={len(unresolved)}")
    for item in unresolved[:40]:
        print(f"  - {item}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
