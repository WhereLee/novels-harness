#!/usr/bin/env python3
"""V1-10b parity: compare every retained legacy session with its harness import.

Active sessions live under data/library/*/sessions and are imported into the
production harness store. Sessions archived by the 2026-12-10 cleanup are
verified in a temporary store so parity is proven without resurrecting them.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bookfriend.app.legacy import (  # noqa: E402
    import_session,
    parity_session,
    read_legacy_sessions,
)
from bookfriend.harness.session.jsonl import JsonlSessionPersistence  # noqa: E402
from bookfriend.library import Library  # noqa: E402


def collect(
    record,
    persistence: JsonlSessionPersistence,
    *,
    backup_root: Path | None,
) -> list[dict]:
    results: list[dict] = []
    for legacy in read_legacy_sessions(record):
        imported = import_session(
            persistence, legacy, record, backup_root=backup_root
        )
        handle = persistence.open(legacy.session_id, access="read")
        try:
            events = list(handle.session.events)
            header = handle.header
        finally:
            handle.close()
        result = parity_session(record, legacy, events, header)
        result["imported"] = imported
        result["logPath"] = str(legacy.log_path)
        results.append(result)
    return results


def main() -> int:
    library = Library(ROOT / "data" / "library")
    production = JsonlSessionPersistence(ROOT / "data" / "harness" / "sessions")
    backup_root = ROOT / "data" / "backups" / "legacy-parity"
    active: list[dict] = []
    archived: list[dict] = []
    for record in library.list():
        active.extend(collect(record, production, backup_root=backup_root))
        archives = sorted((ROOT / "data" / "backups").glob("sessions-cleanup-*"))
        if not archives:
            continue
        sessions_dir = archives[-1] / "sessions"
        if not sessions_dir.is_dir():
            continue
        archived_record = copy.copy(record)
        archived_record.bind(sessions_dir.parent)
        with tempfile.TemporaryDirectory(prefix="v1_10b_parity_") as tmp:
            persistence = JsonlSessionPersistence(Path(tmp) / "sessions")
            archived.extend(
                collect(archived_record, persistence, backup_root=None)
            )

    results = active + archived
    passed = sum(1 for result in results if result["pass"])
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "active": {
            "total": len(active),
            "passed": sum(1 for result in active if result["pass"]),
        },
        "archived": {
            "total": len(archived),
            "passed": sum(1 for result in archived if result["pass"]),
        },
        "sessions": results,
    }
    out = ROOT / "docs" / "harness-v1" / "V1-10b-parity.json"
    out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"parity total={payload['total']} passed={passed} "
        f"failed={payload['failed']} active={payload['active']} "
        f"archived={payload['archived']} -> {out}"
    )
    for result in results:
        if not result["pass"]:
            print(
                f"FAIL {result['sessionId']}: "
                f"{'; '.join(result['diffs'])[:500]}"
            )
    return 0 if payload["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
