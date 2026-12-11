#!/usr/bin/env python3
"""C8 rollback drill: export every live harness session and re-read it.

The exported JSONL/meta pair is parsed by the legacy reader, then the legacy
read face is compared with the harness events via ``parity_session``. A pass
means the old server can serve the session from the rollback export with the
same messages, citations, counts, status, title and pending ask.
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

from bookfriend.app.legacy import (  # noqa: E402
    _legacy_citations_per_turn,
    _legacy_status,
    _legacy_status_values,
    _legacy_title,
    _new_citations_per_turn,
    _new_pending_ask,
    _new_status,
    _status_value,
    export_session,
    parity_session,
    read_legacy_sessions,
)
from bookfriend.harness.projection.definitions import (  # noqa: E402
    SessionListProjection,
)
from bookfriend.harness.session.jsonl import JsonlSessionPersistence  # noqa: E402
from bookfriend.library import Library  # noqa: E402

OUT = ROOT / "docs" / "harness-v1" / "V1-10b-rollback.json"

FORBIDDEN_ROUTES = [
    '"/api/sessions/{session_id}"',
    '"/api/sessions/{session_id}/context"',
    '"/api/sessions/{session_id}/compact"',
    '"/api/sessions/{session_id}/turns',
    '"/api/sessions/{session_id}/messages"',
    '"/api/sessions/{session_id}/cancel"',
    '"/api/books/{book_id}/sessions"',
]


def _route_scan() -> dict:
    source = (ROOT / "src" / "bookfriend" / "server.py").read_text(encoding="utf-8")
    routes = [pattern for pattern in FORBIDDEN_ROUTES if pattern in source]
    env_hits: list[str] = []
    needle = "BOOKFRIEND_" + "HARNESS"
    for suffix in ("*.py", "*.ts", "*.tsx"):
        for path in list((ROOT / "src").rglob(suffix)) + list(
            (ROOT / "scripts").rglob(suffix)
        ) + list((ROOT / "web-next" / "src").rglob(suffix)):
            if needle in path.read_text(encoding="utf-8", errors="ignore"):
                env_hits.append(str(path.relative_to(ROOT)))
    return {
        "oldRoutes": routes,
        "envHits": env_hits,
        "pass": not routes and not env_hits,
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


def _native_result(
    record,
    exported_legacy,
    events,
    header,
    meta: dict,
) -> dict:
    """Rollback view for harness-native sessions.

    Native sessions store the runtime system prompt as events and derive the
    title at read time; the old server does neither. Compare the user/assistant
    read face, derived title, counts, status, citations and pending ask.
    """

    from bookfriend.harness.session.events import (
        derive_event_message,
        message_text,
    )

    diffs: list[str] = []
    old_turns = [
        record_
        for record_ in exported_legacy.records
        if record_.get("type") == "turn"
    ]
    derived: list[dict] = []
    current: dict | None = None
    for event in events:
        if event.type == "turn/start":
            current = {"question": "", "answer": "", "status": "ok"}
            derived.append(current)
            continue
        if current is None:
            continue
        if event.type == "user/message":
            message = derive_event_message(event)
            text = message_text(message).strip() if message else ""
            if text and not current["question"]:
                current["question"] = text
        elif event.type == "assistant/message":
            message = derive_event_message(event)
            text = message_text(message).strip() if message else ""
            if text:
                current["answer"] = text
        elif event.type == "legacy/turn":
            error_status = str(event.data.get("status") or "")
            if error_status in {"failed", "ask", "refused"}:
                current["status"] = error_status
        elif event.type == "turn/end":
            reason = event.data.get("reason") or {}
            kind = str(reason.get("kind") or "completed")
            current["status"] = current["status"] if current["status"] in {
                "failed",
                "ask",
                "refused",
            } else {"completed": "ok", "aborted": "cancelled"}.get(kind, kind)
    old_faces = [
        (
            str(item.get("question") or ""),
            str(item.get("answer") or ""),
            str(item.get("status") or "ok"),
        )
        for item in old_turns
    ]
    new_faces = [
        (item["question"], item["answer"], item["status"]) for item in derived
    ]
    if old_faces != new_faces:
        diffs.append(
            f"turn faces differ: old={len(old_faces)} new={len(new_faces)}"
            f" first_old={old_faces[:1]!r} first_new={new_faces[:1]!r}"
        )
    projection = SessionListProjection()
    state = projection.init(header, 0)
    for event in events:
        state = projection.apply(state, event)
    title = str(projection.view(state).get("title") or "新对话")
    if _legacy_title(exported_legacy) != title:
        diffs.append(f"title differs: old={_legacy_title(exported_legacy)!r} new={title!r}")
    if _legacy_citations_per_turn(record, exported_legacy) != _new_citations_per_turn(
        events
    ):
        diffs.append("citations differ")
    old_counts = _legacy_status_values(exported_legacy)
    new_counts = _status_value(events)
    if old_counts != new_counts:
        diffs.append(f"counts differ: old={old_counts} new={new_counts}")
    old_status = _legacy_status(exported_legacy)
    new_status = _new_status(events)
    if old_status != new_status:
        diffs.append(f"status differs: old={old_status} new={new_status}")
    pending = meta.get("pending_ask")
    old_pending = (
        str(pending.get("question") or "") if isinstance(pending, dict) else ""
    )
    if old_pending != _new_pending_ask(events):
        diffs.append("pending ask differs")
    return {
        "pass": not diffs,
        "messages": sum(
            1
            for question, answer, _ in new_faces
            for text in (question, answer)
            if text
        ),
        "turns": new_counts[0],
        "statusValue": new_status,
        "diffs": diffs,
    }


def main() -> int:
    library = Library(ROOT / "data" / "library")
    persistence = JsonlSessionPersistence(ROOT / "data" / "harness" / "sessions")
    rows: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="v1_10b_rollback_") as tmp:
        out_root = Path(tmp)
        for stat in persistence.list():
            if persistence.path(stat.id).with_suffix(".deleted").is_file():
                continue
            book_id = str(stat.header.metadata.get("bookId") or "")
            record = library.get(book_id) if book_id else None
            if record is None:
                rows.append(
                    {
                        "sessionId": stat.id,
                        "status": "missing-book",
                        "pass": False,
                    }
                )
                continue
            handle = persistence.open(stat.id, access="read")
            try:
                events = list(handle.session.events)
                header = handle.header
            finally:
                handle.close()
            result = export_session(
                persistence, stat.id, record, out_root / record.id / "sessions"
            )
            exported_record = copy.copy(record)
            exported_record.bind(out_root / record.id)
            exported = read_legacy_sessions(exported_record)
            exported_legacy = next(
                (item for item in exported if item.session_id == stat.id), None
            )
            if exported_legacy is None:
                rows.append(
                    {
                        "sessionId": stat.id,
                        "status": "missing-export",
                        "pass": False,
                    }
                )
                continue
            meta_path = Path(result["metaPath"])
            log_path = Path(result["logPath"])
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            imported = any(event.type == "legacy/import" for event in events)
            if imported:
                parity = parity_session(
                    exported_record, exported_legacy, events, header
                )
                view = {
                    "turns": parity["turns"],
                    "messages": parity["messages"],
                    "statusValue": parity["status"],
                    "diffs": parity["diffs"],
                    "pass": parity["pass"],
                }
            else:
                view = _native_result(
                    exported_record, exported_legacy, events, header, meta
                )
            checks = {
                "legacyReadable": True,
                "metaParse": isinstance(meta, dict),
                "parity": view["pass"],
            }
            rows.append(
                {
                    "sessionId": stat.id,
                    "mode": "imported" if imported else "native",
                    "status": "passed" if all(checks.values()) else "failed",
                    "pass": all(checks.values()),
                    "checks": checks,
                    "turns": view["turns"],
                    "messages": view["messages"],
                    "statusValue": view["statusValue"],
                    "diffs": view["diffs"],
                    "activeTurnId": meta.get("active_turn_id", ""),
                    "metaPath": str(meta_path.name),
                    "logPath": str(log_path.name),
                }
            )
    passed = sum(1 for row in rows if row["pass"])
    route_scan = _route_scan()
    ok = bool(rows) and passed == len(rows) and route_scan["pass"]
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provenance": _provenance(),
        "status": "passed" if ok else "failed",
        "routeScan": route_scan,
        "total": len(rows),
        "passed": passed,
        "sessions": rows,
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"rollback status={payload['status']} passed={passed}/{len(rows)} "
        f"-> {OUT}"
    )
    return 0 if payload["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
