#!/usr/bin/env python3
"""C6/C7 evidence: run the barrier-driven concurrency and tombstone probes.

Each case is a pytest test that uses threading.Event/ThreadPoolExecutor to
interleave delete/submit/replace/clear/import and asserts no lost write,
use-after-close, 500 or resurrection. The artifact records per-case outcome.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "harness-v1" / "V1-10b-concurrency.json"
TEST_FILE = "tests/test_app_v1_10b_runtime.py"

CASES = [
    "test_submit_rejected_while_delete_closes_runtime",
    "test_deleting_gate_blocks_writers_and_clear",
    "test_clear_pending_asks_appends_resolution",
    "test_end_replace_keeps_guard_until_close",
    "test_submit_rejected_while_replace_guard_held",
    "test_concurrent_journal_import_of_legacy",
    "test_delete_refuses_running_turn",
    "test_delete_is_tombstoned_and_survives_bootstrap",
    "test_tombstone_hides_unlinked_session_row",
    "test_book_sessions_skips_session_removed_during_read",
    "test_journal_missing_after_delete_race_raises_keyerror",
]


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
    available = Path(TEST_FILE).read_text(encoding="utf-8")
    results = []
    for name in CASES:
        if f"def {name}(" not in available:
            results.append({"case": name, "status": "missing"})
            continue
        started = time.monotonic()
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--no-header",
                "-p",
                "no:cacheprovider",
                f"{TEST_FILE}::{name}",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=300,
        )
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-1:]
        results.append(
            {
                "case": name,
                "status": "passed" if proc.returncode == 0 else "failed",
                "durationMs": int((time.monotonic() - started) * 1000),
                "detail": tail[0] if tail else "",
            }
        )
    passed = sum(1 for item in results if item["status"] == "passed")
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provenance": _provenance(),
        "status": "passed" if passed == len(CASES) else "failed",
        "total": len(CASES),
        "passed": passed,
        "cases": results,
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"concurrency status={payload['status']} passed={passed}/{len(CASES)} "
        f"-> {OUT}"
    )
    return 0 if payload["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
