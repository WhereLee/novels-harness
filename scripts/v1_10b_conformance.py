#!/usr/bin/env python3
"""C2/C3/C4/C5 field-level probes with recorded event sequences.

Each case builds a legacy fixture from the frozen old-format spec, imports it,
and records the observable checks: hidden classes, history anchor sequence,
compaction roundtrip field diff, and pending snapshot fidelity.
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

from evidence_provenance import provenance as _provenance  # noqa: E402

from bookfriend.app.legacy import (  # noqa: E402
    _legacy_messages,
    _new_transcript,
    _value_digest,
    export_session,
    import_session,
    parity_session,
    read_legacy_sessions,
)
from bookfriend.harness.projection.definitions import (  # noqa: E402
    TranscriptProjection,
)
from bookfriend.harness.session.jsonl import JsonlSessionPersistence  # noqa: E402
from bookfriend.library import BookRecord  # noqa: E402

OUT = ROOT / "docs" / "harness-v1" / "V1-10b-conformance.json"


def _record(root: Path, fingerprint: str = "fp-current") -> BookRecord:
    record = BookRecord(
        id="book-1", title="测试书", corpus_fingerprint=fingerprint
    ).bind(root / "book-1")
    record.sessions_dir.mkdir(parents=True, exist_ok=True)
    return record


def _write(
    record: BookRecord,
    session_id: str,
    records: list[dict],
    *,
    meta_extra: dict | None = None,
) -> None:
    (record.sessions_dir / f"{session_id}.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records),
        encoding="utf-8",
    )
    meta = {
        "id": session_id,
        "title": "会话",
        "created_at": "2026-12-11T00:00:00Z",
        "corpus_fingerprint": record.corpus_fingerprint,
    }
    meta.update(meta_extra or {})
    (record.sessions_dir / f"{session_id}.json").write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8"
    )


def _import(record: BookRecord, root: Path, session_id: str):
    persistence = JsonlSessionPersistence(root / "harness" / "sessions")
    legacy = next(
        item
        for item in read_legacy_sessions(record)
        if item.session_id == session_id
    )
    import_session(persistence, legacy, record)
    handle = persistence.open(session_id, access="read")
    try:
        return persistence, legacy, list(handle.session.events), handle.header
    finally:
        handle.close()


def _case_hidden(root: Path) -> dict:
    record = _record(root)
    records = [
        {
            "type": "turn",
            "turn_id": "t1",
            "question": "取消问",
            "answer": "取消答",
            "status": "cancelled",
            "ask": {"question": "取消追问", "options": []},
            "citations": [{"chapter": 1, "title": "一", "line": 1, "text": "取消引"}],
        },
        {
            "type": "turn",
            "turn_id": "t2",
            "question": "出错问",
            "answer": "出错答",
            "status": "error",
        },
        {
            "type": "turn",
            "turn_id": "t3",
            "question": "过期问",
            "answer": "过期答",
            "status": "ok",
            "corpus_fingerprint": "fp-old",
        },
        {
            "type": "turn",
            "turn_id": "t4",
            "question": "正常问",
            "answer": "正常答",
            "status": "ok",
        },
    ]
    _write(record, "hidden", records)
    persistence, legacy, events, header = _import(record, root, "hidden")
    parity = parity_session(record, legacy, events, header)
    hidden_texts = {"取消问", "取消答", "出错问", "出错答", "过期问", "过期答"}
    visible = [
        block["text"]
        for event in events
        if event.type == "user/message"
        for block in event.data["content"]
    ]
    ask_events = [event.data for event in events if event.type == "ask/request"]
    checks = {
        "parity": parity["pass"],
        "legacyTurnCount": len(
            [event for event in events if event.type == "legacy/turn"]
        )
        == 3,
        "noHiddenUser": not (set(visible) & hidden_texts),
        "noHiddenAsk": ask_events == [],
        "visibleMessages": parity["messages"] == 2,
    }
    return {
        "case": "C2-hidden-classes",
        "checks": checks,
        "status": "passed" if all(checks.values()) else "failed",
        "diffs": parity["diffs"],
    }


def _case_history(root: Path) -> dict:
    record = _record(root)
    records = [
        {"type": "turn", "turn_id": "t1", "question": "问1", "answer": "答1", "status": "ok"},
        {"type": "turn", "turn_id": "t2", "question": "问2", "answer": "答2", "status": "ok"},
        {
            "type": "turn",
            "turn_id": "t3",
            "question": "问3",
            "answer": "答3",
            "status": "ok",
            "history": [
                {"role": "system", "content": "摘要"},
                {"role": "developer", "content": "约束"},
                {"role": "user", "content": "历史问"},
                {"role": "assistant", "content": "历史答"},
            ],
        },
    ]
    _write(record, "anchor", records)
    persistence, legacy, events, header = _import(record, root, "anchor")
    parity = parity_session(record, legacy, events, header)
    sequence = [
        {
            "seq": event.seq,
            "type": event.type,
            "ignorable": bool(event.ignorable),
        }
        for event in events
        if event.type
        in {
            "turn/start",
            "user/message",
            "assistant/message",
            "system/message",
            "developer/message",
            "legacy/turn",
            "turn/end",
        }
    ]
    pre_anchor = [
        event
        for event in events
        if event.type == "legacy/turn"
        and int(event.data.get("turn") or 0) <= 2
    ]
    transcript = TranscriptProjection()
    state: list = []
    for event in events:
        state = transcript.apply(state, event)
    ui_types = {entry.get("type") for entry in state}
    visible_user = [
        block["text"]
        for event in events
        if event.type == "user/message"
        for block in event.data.get("content") or []
    ]
    checks = {
        "parity": parity["pass"],
        "preAnchorOnlyLegacy": len(pre_anchor) == 2
        and visible_user == ["历史问"],
        "systemVisible": any(event.type == "system/message" for event in events),
        "developerVisible": any(
            event.type == "developer/message" for event in events
        ),
        "oldMessagesIncludeHistory": _legacy_messages(record, legacy)
        == _new_transcript(events),
        "uiTranscriptOnlyChat": ui_types <= {"user/message", "assistant/message"},
    }
    return {
        "case": "C3-history-anchor",
        "checks": checks,
        "sequence": sequence,
        "uiEventTypes": sorted(str(item) for item in ui_types),
        "status": "passed" if all(checks.values()) else "failed",
        "diffs": parity["diffs"],
    }


def _case_compaction(root: Path) -> dict:
    record = _record(root)
    compaction = {
        "ts": "2026-12-11T00:00:01Z",
        "type": "compaction",
        "manual": True,
        "history": [
            {"role": "system", "content": "压缩摘要"},
            {"role": "user", "content": "旧问"},
            {"role": "assistant", "content": "旧答"},
        ],
        "before_tokens": 100,
        "after_tokens": 40,
        "covered_turns": 2,
        "kept_messages": 3,
        "dropped_messages": 5,
        "summary": "压缩摘要",
        "summary_chars": 4,
        "mode": "auto",
    }
    records = [
        {"type": "turn", "turn_id": "t1", "question": "问1", "answer": "答1", "status": "ok"},
        compaction,
        {"type": "turn", "turn_id": "t2", "question": "问2", "answer": "答2", "status": "ok"},
    ]
    _write(record, "compact", records)
    persistence, legacy, events, header = _import(record, root, "compact")
    out_root = root / "export"
    export_session(
        persistence, "compact", record, out_root / record.id / "sessions"
    )
    exported_record = copy.copy(record)
    exported_record.bind(out_root / record.id)
    exported = read_legacy_sessions(exported_record)[0]
    exported_compaction = next(
        item for item in exported.records if item.get("type") == "compaction"
    )
    missing = sorted(set(compaction) - set(exported_compaction))
    mismatched = sorted(
        key
        for key, value in compaction.items()
        if exported_compaction.get(key) != value
    )
    order = [item.get("type") for item in exported.records]
    checks = {
        "noMissingFields": not missing,
        "noMismatchedFields": not mismatched,
        "orderPreserved": order == ["turn", "compaction", "turn"],
        "reimportParity": parity_session(
            exported_record, exported, events, header
        )["pass"],
    }
    return {
        "case": "C4-compaction-roundtrip",
        "checks": checks,
        "missingFields": missing,
        "mismatchedFields": mismatched,
        "digest": _value_digest(exported_compaction),
        "status": "passed" if all(checks.values()) else "failed",
    }


def _case_snapshot(root: Path) -> dict:
    record = _record(root)
    snapshot = {
        "status": "running",
        "status_text": "生成中",
        "text": "半截回答",
        "reasoning": "想法",
        "process": [{"step": "检索"}],
        "last_event_seq": 7,
        "elapsed_ms": 1234,
    }
    records = [
        {
            "type": "turn_start",
            "turn_id": "t1",
            "question": "问1",
            "ts": "2026-12-11T00:00:00Z",
        },
        {"type": "turn_snapshot", "turn_id": "t1", **snapshot},
    ]
    _write(record, "pending", records)
    persistence, legacy, events, header = _import(record, root, "pending")
    pending = next(
        event for event in events if event.type == "legacy/pending-turn"
    )
    out_root = root / "export"
    export_session(
        persistence, "pending", record, out_root / record.id / "sessions"
    )
    exported_record = copy.copy(record)
    exported_record.bind(out_root / record.id)
    exported = read_legacy_sessions(exported_record)[0]
    exported_snapshot = next(
        item for item in exported.records if item.get("type") == "turn_snapshot"
    )
    exported_meta = exported.meta
    checks = {
        "noForgedTurnStart": not any(
            event.type == "user/message"
            and any(
                block.get("text") == "问1"
                for block in event.data.get("content") or []
            )
            for event in events
        ),
        "snapshotFields": pending.data.get("snapshot") == {
            "type": "turn_snapshot",
            "turn_id": "t1",
            **snapshot,
        },
        "exportTypes": [item.get("type") for item in exported.records]
        == ["turn_start", "turn_snapshot"],
        "exportSnapshot": all(
            exported_snapshot.get(key) == value
            for key, value in snapshot.items()
        ),
        "metaActive": exported_meta.get("active_turn_id") == "t1"
        and exported_meta.get("active_status") == "running",
    }
    return {
        "case": "C5-pending-snapshot",
        "checks": checks,
        "status": "passed" if all(checks.values()) else "failed",
        "digest": _value_digest(exported_snapshot),
    }


def main() -> int:
    cases = []
    with tempfile.TemporaryDirectory(prefix="v1_10b_conformance_") as tmp:
        root = Path(tmp)
        for index, case in enumerate(
            (_case_hidden, _case_history, _case_compaction, _case_snapshot)
        ):
            cases.append(case(root / f"c{index}"))
    passed = sum(1 for case in cases if case["status"] == "passed")
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provenance": _provenance(),
        "status": "passed" if passed == len(cases) else "failed",
        "total": len(cases),
        "passed": passed,
        "cases": cases,
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"conformance status={payload['status']} passed={passed}/{len(cases)} -> {OUT}")
    return 0 if payload["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
