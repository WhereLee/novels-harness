#!/usr/bin/env python3
"""C9 evidence scan: no credentials, signatures or full prompts in artifacts.

Scans the V1-10b JSON/JSONL evidence files only (design docs are not evidence).
Usage counters such as ``prompt_tokens`` are metrics, not prompt content, and
are explicitly excluded (D-80).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "harness-v1" / "V1-10b-evidence-scan.json"

PATTERNS = {
    "api_key": re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    "bearer": re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}"),
    "signature": re.compile(r'"(?:x-)?signature"\s*:\s*"[^"]+"', re.I),
    "prompt": re.compile(r'"prompt"\s*:', re.I),
    "api_key_field": re.compile(r'"(?:api[_-]?key)"\s*:\s*"[^"]+"', re.I),
}


def _provenance() -> dict:
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=ROOT, text=True
            ).strip()
        )
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = "", None
    return {
        "commit": commit,
        "dirty": dirty,
        "command": "python scripts/" + Path(__file__).name
        + "".join(f" {arg}" for arg in sys.argv[1:]),
    }


def main() -> int:
    files = sorted(
        path
        for path in (ROOT / "docs" / "harness-v1").glob("V1-10b-*")
        if path.suffix in {".json", ".jsonl"}
    )
    hits: list[dict] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        for name, pattern in PATTERNS.items():
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                hits.append(
                    {
                        "file": str(path.relative_to(ROOT)),
                        "line": line,
                        "pattern": name,
                    }
                )
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provenance": _provenance(),
        "status": "passed" if not hits else "failed",
        "scanned": [str(path.relative_to(ROOT)) for path in files],
        "hits": hits,
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"evidence scan status={payload['status']} files={len(files)} "
        f"hits={len(hits)} -> {OUT}"
    )
    return 0 if not hits else 1


if __name__ == "__main__":
    raise SystemExit(main())
