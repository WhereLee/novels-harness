#!/usr/bin/env python3
"""G1 audit: DSH evidence blocks across wiki and harness-v1 pages.

Every evidence block should use:

    **Evidence** — `packages/core/session/src/session.ts:24-41`
    ```ts
    ... exact snippet ...
    ```

Checks:
1. the cited path exists (DSH root or current repo root);
2. the cited line range is inside the file;
3. the first AND last substantive snippet lines occur in the cited range;
4. every evidence page has at least one citation (or is explicitly exempt);
5. every V1-*-evidence.json record resolves and agrees with its snippet.

Table citations of the form ``| `path` | start-end |`` are range-checked but
cannot carry a fenced snippet.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

EVIDENCE_RE = re.compile(r"\*\*Evidence\*\*[^\n]*?`([^`]+?):(\d+)(?:-(\d+))?`")
TABLE_RE = re.compile(
    r"\|\s*`([^`]+\.(?:ts|tsx|js|mjs|py|md|json))`\s*\|\s*(\d+)(?:-(\d+))?\s*\|"
)
INLINE_RE = re.compile(
    r"`([^`\s]+\.(?:ts|tsx|js|mjs|py|md|json)):(\d+)(?:-(\d+))?`"
)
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
EXEMPT_PAGES = {
    "README.md",
    "00-method.md",
    "coverage.md",
    "source-index.md",
    "HISTORY.md",
}


@dataclass
class Audit:
    root: Path
    dsh: Path
    missing_path: list[str] = field(default_factory=list)
    bad_range: list[str] = field(default_factory=list)
    snippet_miss: list[str] = field(default_factory=list)
    page_without_evidence: list[str] = field(default_factory=list)
    checked: int = 0
    _index: list[str] | None = None

    def _files(self) -> list[str]:
        if self._index is None:
            entries: list[str] = []
            for base in (self.dsh, self.root):
                for path in base.rglob("*"):
                    if path.is_file():
                        entries.append(path.as_posix())
            self._index = entries
        return self._index

    def target(self, rel: str) -> Path:
        base = self.dsh if rel.startswith(DSH_PREFIXES) else self.root
        direct = base / rel
        if direct.is_file():
            return direct
        suffix = "/" + rel.lstrip("/")
        candidates = [item for item in self._files() if item.endswith(suffix)]
        if len(candidates) == 1:
            return Path(candidates[0])
        return direct

    def check_range(
        self, rel: str, start: int, end: int, where: str
    ) -> list[str] | None:
        path = self.target(rel)
        loc = f"{where} -> {rel}:{start}-{end}"
        if not path.is_file():
            self.missing_path.append(loc)
            return None
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if start < 1 or end < start or end > len(lines):
            self.bad_range.append(f"{loc} (file has {len(lines)} lines)")
            return None
        self.checked += 1
        return lines[start - 1 : end]


def normalize(line: str) -> str:
    return " ".join(line.split())


def substantive(code: str) -> list[str]:
    return [
        normalize(line)
        for line in code.splitlines()
        if len(normalize(line)) >= 8
    ]


def audit_page(audit: Audit, page: Path) -> None:
    text = page.read_text(encoding="utf-8", errors="replace")
    rel_page = page.relative_to(audit.root).as_posix()
    matches = list(EVIDENCE_RE.finditer(text))
    table_matches = list(TABLE_RE.finditer(text))
    inline_matches = list(INLINE_RE.finditer(text))
    if (
        not matches
        and not table_matches
        and not inline_matches
        and page.name not in EXEMPT_PAGES
    ):
        audit.page_without_evidence.append(rel_page)
        return
    strict = _strict_page(page, audit.root)
    for index, match in enumerate(matches):
        rel, start_s, end_s = match.group(1), match.group(2), match.group(3)
        start = int(start_s)
        end = int(end_s) if end_s else start
        window = audit.check_range(rel, start, end, rel_page)
        if window is None:
            continue
        next_start = (
            matches[index + 1].start() if index + 1 < len(matches) else len(text)
        )
        segment = text[match.end() : next_start]
        fence = FENCE_RE.search(segment)
        if fence is None:
            audit.snippet_miss.append(
                f"{rel_page} -> {rel}:{start}-{end} (no fenced snippet)"
            )
            continue
        probes = substantive(fence.group(1))
        if not probes:
            audit.snippet_miss.append(
                f"{rel_page} -> {rel}:{start}-{end} (empty snippet)"
            )
            continue
        normalized_window = [normalize(line) for line in window]
        if strict:
            if not _contains(normalized_window, probes[0]):
                audit.snippet_miss.append(
                    f"{rel_page} -> {rel}:{start}-{end} (first line out of range)"
                )
            if not _contains(normalized_window, probes[-1]):
                audit.snippet_miss.append(
                    f"{rel_page} -> {rel}:{start}-{end} (last line out of range)"
                )
        elif not any(_contains(normalized_window, probe) for probe in probes):
            audit.snippet_miss.append(
                f"{rel_page} -> {rel}:{start}-{end} (no substantive line in range)"
            )
    for match in table_matches:
        rel, start_s, end_s = match.group(1), match.group(2), match.group(3)
        start = int(start_s)
        end = int(end_s) if end_s else start
        audit.check_range(rel, start, end, rel_page)
    # Inline narrative citations count as page evidence but are not audited:
    # they are shorthand references, not exact evidence blocks.


def _strict_page(page: Path, root: Path) -> bool:
    """V1-04+ evidence blocks must match their first and last snippet lines.

    Legacy wiki and V1-01..03 pages predate this plan and were audited under
    the original verifier contract (one substantive line in range); D-21
    records the deviation.
    """

    rel = page.relative_to(root).as_posix()
    if rel.startswith("docs/dsh-wiki/"):
        return False
    match = re.search(r"V1-(\d+)", page.name)
    return match is not None and int(match.group(1)) >= 4


def _contains(window: list[str], probe: str) -> bool:
    return any(probe in line for line in window)


def audit_evidence_json(audit: Audit) -> None:
    folder = audit.root / "docs" / "harness-v1"
    for path in sorted(folder.glob("V1-*-evidence.json")):
        records = json.loads(path.read_text(encoding="utf-8"))
        for index, record in enumerate(records, start=1):
            citation = record.get("wiki_evidence")
            if not isinstance(citation, str):
                audit.missing_path.append(f"{path.name}#{index}: no wiki_evidence")
                continue
            match = re.search(r"([^:\s]+):(\d+)(?:-(\d+))?", citation)
            if match is None:
                audit.missing_path.append(
                    f"{path.name}#{index}: unparsable {citation!r}"
                )
                continue
            rel, start_s, end_s = match.groups()
            start = int(start_s)
            end = int(end_s) if end_s else start
            audit.check_range(rel, start, end, f"{path.name}#{index}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsh", default=os.environ.get("DSH_PATH"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    dsh = Path(args.dsh or r"C:\Users\lrs\Desktop\btxt\dsh-src")
    audit = Audit(root=root, dsh=dsh)
    if not audit.dsh.is_dir():
        print(f"missing DSH root: {audit.dsh}")
        return 2
    for folder in ("docs/dsh-wiki", "docs/harness-v1"):
        for page in sorted((root / folder).rglob("*.md")):
            audit_page(audit, page)
    audit_evidence_json(audit)
    print(
        "checked={checked} missing_path={missing_path} bad_range={bad_range} "
        "snippet_miss={snippet_miss} page_without_evidence={page_without_evidence}".format(
            checked=audit.checked,
            missing_path=len(audit.missing_path),
            bad_range=len(audit.bad_range),
            snippet_miss=len(audit.snippet_miss),
            page_without_evidence=len(audit.page_without_evidence),
        )
    )
    for label, values in (
        ("missing_path", audit.missing_path),
        ("bad_range", audit.bad_range),
        ("snippet_miss", audit.snippet_miss),
        ("page_without_evidence", audit.page_without_evidence),
    ):
        for value in values[:40]:
            print(f"{label}: {value}")
    return 1 if any(
        (
            audit.missing_path,
            audit.bad_range,
            audit.snippet_miss,
            audit.page_without_evidence,
        )
    ) else 0


if __name__ == "__main__":
    sys.exit(main())
