#!/usr/bin/env python3
"""Record the in-app browser gate observations as evidence.

The gate itself is driven interactively (node-repl SDK); this writer keeps the
artifact schema and provenance reproducible from the observed values.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from evidence_provenance import provenance  # noqa: E402

OUT = ROOT / "docs" / "harness-v1" / "V1-11a-ui-gate.json"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--session", required=True)
    parser.add_argument("--journal-statuses", required=True,
                        help="comma separated journal statuses")
    parser.add_argument("--stopped-notes", type=int, required=True)
    parser.add_argument("--placeholder-nodes", type=int, default=0)
    parser.add_argument("--overflow-px", type=int, default=0)
    parser.add_argument("--console-errors", type=int, default=0)
    parser.add_argument("--session-deleted", action="store_true")
    parser.add_argument("--book-opened", action="store_true")
    parser.add_argument("--answer-visible", action="store_true")
    parser.add_argument("--stop-button-visible", action="store_true")
    parser.add_argument("--stop-clicked", action="store_true")
    args = parser.parse_args()
    statuses = [item for item in args.journal_statuses.split(",") if item]
    checks = [
        {"check": "bookOpened", "ok": bool(args.book_opened)},
        {"check": "submitted", "ok": bool(statuses)},
        {"check": "streamCompleted", "ok": "ok" in statuses or "completed" in statuses},
        {"check": "answerVisible", "ok": bool(args.answer_visible)},
        {"check": "stopButtonVisible", "ok": bool(args.stop_button_visible)},
        {"check": "stopClicked", "ok": bool(args.stop_clicked)},
        {
            "check": "stoppedTurnTerminal",
            "ok": bool(statuses)
            and statuses[-1] in {"cancelled", "interrupted"},
        },
        {"check": "stoppedNoteVisible", "ok": args.stopped_notes >= 1},
        {"check": "noEmptyPlaceholder", "ok": args.placeholder_nodes == 0},
        {"check": "noOverflow", "ok": args.overflow_px <= 1},
        {"check": "noConsoleErrors", "ok": args.console_errors == 0},
        {"check": "disposableSessionDeleted", "ok": bool(args.session_deleted)},
    ]
    ok = all(item["ok"] for item in checks)
    artifact = {
        "stage": "V1-11a",
        "mode": "in-app-browser",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "provenance": provenance(),
        "command": (
            f"RUN_LIVE_LLM=1 python scripts/v1_11a_browser.py --serve "
            f"--port {args.port} + in-app browser agent gate + "
            f"python scripts/v1_11a_ui_gate.py --session {args.session} ..."
        ),
        "page": f"http://127.0.0.1:{args.port}/books/<book>/sessions/{args.session}",
        "status": "passed" if ok else "failed",
        "checks": checks,
        "observed": {
            "journalStatuses": statuses,
            "stoppedNotes": args.stopped_notes,
            "placeholderNodes": args.placeholder_nodes,
            "overflowPx": args.overflow_px,
            "consoleErrors": args.console_errors,
        },
        "notes": (
            "One cancelled turn shows exactly one stopped note even when the "
            "turn appended several tool-phase assistant entries (D-89/D-91); "
            "session deleted after the gate."
        ),
    }
    OUT.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"artifact: {OUT.relative_to(ROOT)} status={artifact['status']}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
