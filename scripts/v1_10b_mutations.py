#!/usr/bin/env python3
"""Contract §2 Round B mutations: every mutation must be killed by a probe.

Copies the source tree to a temp dir, injects one mutation at a time, runs the
frozen probe test, and restores the file. A surviving mutation fails the run.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "harness-v1" / "V1-10b-mutations.json"

MUTATIONS = [
    {
        "id": "M1",
        "target": "src/bookfriend/app/legacy.py",
        "old": '        return {"kind": "aborted", "reason": {"kind": "user"}}',
        "new": '        return {"kind": "completed", "reason": {"kind": "user"}}',
        "probe": "tests/test_app_v1_10b_legacy.py::test_hidden_turns_keep_text_and_parity",
    },
    {
        "id": "M2",
        "target": "src/bookfriend/app/legacy.py",
        "old": "        if isinstance(history, list) and history and is_current(record_):\n            out = [",
        "new": (
            "        if (\n"
            "            isinstance(history, list)\n"
            "            and history\n"
            "            and is_current(record_)\n"
            "            and not out\n"
            "        ):\n"
            "            out = ["
        ),
        "probe": "tests/test_app_v1_10b_legacy.py::test_two_current_history_records_last_wins",
    },
    {
        "id": "M3",
        "target": "src/bookfriend/app/legacy.py",
        "old": "        else:\n            if question and ask_pending:",
        "new": "        else:\n            if ask_question:\n                emit_ask()\n            if question and ask_pending:",
        "probe": "tests/test_app_v1_10b_legacy.py::test_hidden_turn_does_not_raise_pending_ask",
    },
    {
        "id": "M4",
        "target": "src/bookfriend/app/legacy.py",
        "old": (
            "                    \"citations\": (\n"
            "                        stored_citations.get(turn)\n"
            "                        or raw_citations.get(turn)\n"
            "                        or citations.get(turn)\n"
            "                        or []\n"
            "                    ),"
        ),
        "new": (
            "                    \"citations\": (\n"
            "                        raw_citations.get(turn)\n"
            "                        or citations.get(turn)\n"
            "                        or []\n"
            "                    ),"
        ),
        "probe": "tests/test_app_v1_10b_legacy.py::test_hidden_turn_keeps_stored_citations_for_export",
    },
    {
        "id": "M5",
        "target": "src/bookfriend/app/runtime.py",
        "old": "            self._deleting.add(session_id)\n",
        "new": "",
        "probe": "tests/test_app_v1_10b_runtime.py::test_submit_rejected_while_delete_closes_runtime",
    },
    {
        "id": "M6",
        "target": "src/bookfriend/app/runtime.py",
        "old": "            if runtime.record.id in self._replacing:\n                raise SessionBusy(\"这本书正在替换正文\")\n",
        "new": "",
        "probe": "tests/test_app_v1_10b_runtime.py::test_submit_rejected_while_replace_guard_held",
    },
    {
        "id": "M7",
        "target": "src/bookfriend/app/legacy.py",
        "old": '                    "type": "turn_start",',
        "new": '                    "type": "turn",',
        "probe": "tests/test_app_v1_10b_legacy.py::test_snapshot_only_turn_stays_out_of_transcript",
    },
    {
        "id": "M8",
        "target": "src/bookfriend/harness/projection/definitions.py",
        "old": '                    item["turnStatus"] = status',
        "new": "                    pass",
        "probe": "tests/test_app_v1_10b_legacy.py::test_transcript_turn_status_for_imported_reasons",
    },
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


def _run_probe(root: Path, probe: str) -> tuple[int, str]:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--no-header",
            "-p",
            "no:cacheprovider",
            probe,
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=300,
    )
    tail = (proc.stdout + proc.stderr).strip().splitlines()[-1:]
    return proc.returncode, tail[0] if tail else ""


def main() -> int:
    ignore = shutil.ignore_patterns(
        ".git",
        "data",
        "docs",
        "web",
        "web-next",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
    )
    results = []
    with tempfile.TemporaryDirectory(prefix="v1_10b_mutations_") as tmp:
        root = Path(tmp) / "repo"
        shutil.copytree(ROOT, root, ignore=ignore)
        baseline: dict[str, bool] = {}
        for mutation in MUTATIONS:
            probe = mutation["probe"]
            if probe not in baseline:
                code, detail = _run_probe(root, probe)
                baseline[probe] = code == 0
                if code != 0:
                    results.append(
                        {
                            "id": mutation["id"],
                            "probe": probe,
                            "killed": False,
                            "detail": f"baseline failed: {detail}",
                        }
                    )
                    continue
            target = root / mutation["target"]
            original = target.read_text(encoding="utf-8")
            count = original.count(mutation["old"])
            if count != 1:
                results.append(
                    {
                        "id": mutation["id"],
                        "probe": probe,
                        "killed": False,
                        "detail": f"anchor count={count}",
                    }
                )
                continue
            target.write_text(
                original.replace(mutation["old"], mutation["new"]), encoding="utf-8"
            )
            try:
                code, detail = _run_probe(root, probe)
            finally:
                target.write_text(original, encoding="utf-8")
            results.append(
                {
                    "id": mutation["id"],
                    "probe": probe,
                    "killed": code != 0,
                    "detail": detail,
                }
            )
    killed = sum(1 for item in results if item["killed"])
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provenance": _provenance(),
        "status": "passed" if killed == len(MUTATIONS) else "failed",
        "total": len(MUTATIONS),
        "killed": killed,
        "mutations": results,
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"mutations status={payload['status']} killed={killed}/{len(MUTATIONS)} "
        f"-> {OUT}"
    )
    return 0 if payload["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
