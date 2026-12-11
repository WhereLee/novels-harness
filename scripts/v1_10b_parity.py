#!/usr/bin/env python3
"""V1-10b parity: compare every retained legacy session with its harness import.

Active sessions live under data/library/*/sessions and are imported into the
production harness store. Sessions archived by the 2026-12-10 cleanup are
verified in a temporary store so parity is proven without resurrecting them.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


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
        result["logPath"] = str(legacy.log_path) if legacy.log_path else ""
        result["recordCount"] = len(legacy.records)
        result["hasLog"] = bool(
            legacy.log_path is not None and legacy.log_path.is_file()
        )
        roles: dict[str, int] = {}
        for source in legacy.records:
            history = source.get("history")
            if not isinstance(history, list):
                continue
            for item in history:
                if isinstance(item, dict):
                    role = str(item.get("role") or "")
                    roles[role] = roles.get(role, 0) + 1
        result["historyRoles"] = roles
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

    results = [*active, *archived]
    for result in active:
        result["source"] = "active"
    for result in archived:
        result["source"] = "archived"
    counts_by_id: dict[str, int] = {}
    for result in results:
        session_id = str(result["sessionId"])
        counts_by_id[session_id] = counts_by_id.get(session_id, 0) + 1
    for result in results:
        session_id = str(result["sessionId"])
        if counts_by_id[session_id] > 1:
            result["duplicateOf"] = session_id
    results.sort(key=lambda item: (str(item["sessionId"]), item["source"]))
    passed = sum(1 for result in results if result["pass"])
    metadata_only = sum(1 for result in results if not result["hasLog"])
    history_roles: dict[str, int] = {}
    for result in results:
        for role, count in result.get("historyRoles", {}).items():
            history_roles[role] = history_roles.get(role, 0) + count
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provenance": _provenance(),
        "historyRoles": history_roles,
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "uniqueSessions": len(counts_by_id),
        "duplicateRows": sum(1 for count in counts_by_id.values() if count > 1),
        "metadataOnly": metadata_only,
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
