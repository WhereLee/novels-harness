#!/usr/bin/env python3
"""V1-11a recovery matrix: crash cold-read, restart/tombstone, multi-tab mux.

Each probe builds a throwaway library root so product data is never touched.
The multi-tab probe drives the real ``/api/remote.mux`` websocket with two
clients and asserts both receive the identical seq/patch for one commit.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from fastapi.testclient import TestClient  # noqa: E402

from bookfriend.app.runtime import ProductionHarness  # noqa: E402
from bookfriend.harness.api.fastapi import create_app  # noqa: E402
from bookfriend.library import BookRecord  # noqa: E402
from evidence_provenance import provenance  # noqa: E402

OUT = ROOT / "docs" / "harness-v1" / "V1-11a-recovery.json"


class StubLibrary:
    def __init__(self, record: BookRecord) -> None:
        self.record = record

    def list(self) -> list[BookRecord]:
        return [self.record]

    def get(self, book_id: str) -> BookRecord | None:
        return self.record if book_id == self.record.id else None


def make_harness(tmp: Path) -> tuple[ProductionHarness, BookRecord]:
    record = BookRecord(
        id="book-1", title="恢复测试书", corpus_fingerprint="fp-rec"
    ).bind(tmp / "library" / "book-1")
    record.sessions_dir.mkdir(parents=True, exist_ok=True)
    harness = ProductionHarness(StubLibrary(record), data_root=tmp / "data")
    harness.bootstrap()
    return harness, record


def append_turn(handle, turn: int, *, close_turn: bool) -> None:
    handle.session.append("turn/start", {"turn": turn, "turn_id": f"t{turn}"})
    handle.session.append(
        "user/message",
        {
            "id": f"u{turn}",
            "role": "user",
            "content": [{"type": "text", "text": f"第 {turn} 个问题"}],
        },
    )
    handle.session.append(
        "assistant/message",
        {
            "turn": turn,
            "step": 1,
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": f"第 {turn} 个回答"}],
            },
            "stream": [{"kind": "text", "text": f"第 {turn} 个回答", "time": 1}],
        },
    )
    if close_turn:
        handle.session.append(
            "turn/end", {"turn": turn, "reason": {"kind": "completed"}}
        )
    handle.session.flush()


def probe_crash() -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="v111a-crash-"))
    checks: list[tuple[str, bool, str]] = []
    try:
        harness, record = make_harness(tmp)
        session_id = harness.create_session(record.id)["id"]
        handle = harness.persistence.open(session_id, access="write")
        append_turn(handle, 1, close_turn=False)
        handle.close()
        harness.close()

        path = harness.persistence.path(session_id)
        disk_bytes_before = path.read_bytes()
        disk_types = [
            json.loads(line)["type"]
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        checks.append(
            ("disk_has_open_turn", "turn/end" not in disk_types, str(disk_types))
        )

        revived, _ = make_harness(tmp)
        journal = revived.journal_entries(session_id)
        entries = journal["entries"]
        checks.append(("journal_turn_count", len(entries) == 1, str(len(entries))))
        checks.append(
            (
                "journal_last_status_interrupted",
                entries and entries[-1]["status"] == "interrupted",
                str(entries[-1]["status"] if entries else ""),
            )
        )
        rows = revived.book_sessions(record.id)
        row = next((item for item in rows if item["id"] == session_id), {})
        checks.append(
            (
                "list_status_interrupted",
                row.get("status") == "interrupted" and row.get("active_turn") == 0,
                json.dumps(row, ensure_ascii=False, default=str),
            )
        )
        disk_bytes_after = path.read_bytes()
        disk_after = [
            json.loads(line)["type"]
            for line in disk_bytes_after.decode("utf-8").splitlines()
            if line.strip()
        ]
        checks.append(
            (
                "disk_untouched_by_cold_read",
                disk_bytes_after == disk_bytes_before and disk_after == disk_types,
                f"bytes={len(disk_bytes_after)} types={len(disk_after)}",
            )
        )
        revived.close()
    except Exception:
        checks.append(("probe_crash_exception", False, traceback.format_exc()))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return checks


def probe_restart_tombstone() -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="v111a-restart-"))
    checks: list[tuple[str, bool, str]] = []
    try:
        harness, record = make_harness(tmp)
        kept = harness.create_session(record.id)["id"]
        doomed = harness.create_session(record.id)["id"]
        for session_id in (kept, doomed):
            handle = harness.persistence.open(session_id, access="write")
            append_turn(handle, 1, close_turn=True)
            handle.close()
        before_journal = len(harness.journal_entries(kept)["entries"])
        harness.delete_session(doomed)
        before_rows = sorted(
            (row["id"], row["status"]) for row in harness.book_sessions(record.id)
        )
        tombstone = harness._tombstone_path(doomed)
        checks.append(
            ("tombstone_written", tombstone.is_file(), "<session>.deleted")
        )
        harness.close()

        revived, _ = make_harness(tmp)
        after_rows = sorted(
            (row["id"], row["status"]) for row in revived.book_sessions(record.id)
        )
        checks.append(
            (
                "restart_rows_consistent",
                before_rows == after_rows and doomed not in {row[0] for row in after_rows},
                f"before={before_rows} after={after_rows}",
            )
        )
        checks.append(
            (
                "restart_journal_consistent",
                len(revived.journal_entries(kept)["entries"]) == before_journal,
                f"before={before_journal}",
            )
        )
        try:
            revived.journal_entries(doomed)
            tombstone_hidden = False
        except KeyError:
            tombstone_hidden = True
        checks.append(
            (
                "tombstone_survives_restart",
                tombstone_hidden and not revived.persistence.path(doomed).is_file(),
                f"hidden={tombstone_hidden}",
            )
        )
        checks.append(
            (
                "tombstone_file_still_present",
                tombstone.is_file(),
                "<session>.deleted",
            )
        )
        revived.close()
    except Exception:
        checks.append(("probe_restart_exception", False, traceback.format_exc()))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return checks


def probe_multi_tab() -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="v111a-tabs-"))
    checks: list[tuple[str, bool, str]] = []
    try:
        harness, record = make_harness(tmp)
        session_id = harness.create_session(record.id)["id"]
        handle = harness.persistence.open(session_id, access="write")
        handle.session.append(
            "user/message",
            {
                "id": "u1",
                "role": "user",
                "content": [{"type": "text", "text": "先聊一句"}],
            },
        )
        handle.session.append(
            "ask/request",
            {"question": "你想聊谁？", "options": ["张三", "李四"]},
        )
        handle.session.flush()
        handle.close()
        # Production idle path: bootstrap-style read registration, no runtime.
        harness._register_read(session_id)

        app = create_app(harness.service)
        with TestClient(app) as client:
            with client.websocket_connect("/api/remote.mux") as tab_a, \
                    client.websocket_connect("/api/remote.mux") as tab_b, \
                    client.websocket_connect("/api/remote.mux") as tab_c:
                snapshots = []
                for ws in (tab_a, tab_b):
                    ws.send_json(
                        {
                            "type": "open",
                            "streamId": "st1",
                            "sessionId": session_id,
                            "afterSeq": 0,
                        }
                    )
                    frame = ws.receive_json()
                    checks.append(
                        (
                            f"open_frame_tab_{len(snapshots)}",
                            frame.get("type") == "open",
                            str(frame.get("type")),
                        )
                    )
                    snapshots.append(frame["snapshot"])
                    ws.send_json(
                        {
                            "type": "accept",
                            "streamId": "st1",
                            "generation": frame["generation"],
                            "seq": frame["seq"],
                        }
                    )
                ask_a = snapshots[0]["projections"]["pendingAsk"]["value"]
                ask_b = snapshots[1]["projections"]["pendingAsk"]["value"]
                checks.append(
                    (
                        "both_snapshots_see_pending_ask",
                        ask_a == ask_b
                        and ask_a
                        and ask_a["question"] == "你想聊谁？",
                        "<pending ask present>",
                    )
                )

                tab_c.send_json(
                    {
                        "type": "open",
                        "streamId": "st9",
                        "sessionId": session_id,
                        "afterSeq": 0,
                    }
                )
                opened_c = tab_c.receive_json()
                checks.append(
                    ("unaccepted_open", opened_c.get("type") == "open",
                     str(opened_c.get("type")))
                )
                stray: dict = {}

                def read_c() -> None:
                    try:
                        stray["frame"] = tab_c.receive_json()
                    except Exception:
                        pass

                reader = threading.Thread(target=read_c, daemon=True)
                reader.start()

                cleared = harness.clear_pending_asks(record.id)
                checks.append(("clear_pending_asks_count", cleared == 1, str(cleared)))

                frames = [tab_a.receive_json(), tab_b.receive_json()]
                checks.append(
                    (
                        "both_receive_item",
                        all(frame.get("type") == "item" for frame in frames),
                        str([frame.get("type") for frame in frames]),
                    )
                )
                checks.append(
                    (
                        "same_seq",
                        frames[0]["seq"] == frames[1]["seq"],
                        f"{frames[0]['seq']} vs {frames[1]['seq']}",
                    )
                )
                keys = [
                    [(patch["key"], patch["value"]) for patch in frame["patches"]]
                    for frame in frames
                ]
                checks.append(
                    ("same_patches", keys[0] == keys[1], json.dumps(keys, default=str))
                )
                ask_patches = [
                    patch for patch in frames[0]["patches"]
                    if patch["key"] == "pendingAsk"
                ]
                checks.append(
                    (
                        "pending_ask_cleared",
                        bool(ask_patches) and ask_patches[0]["value"] is None,
                        json.dumps(ask_patches, default=str),
                    )
                )
                final = harness.service.snapshot(session_id)["projections"]
                checks.append(
                    (
                        "final_snapshot_pending_ask_null",
                        final["pendingAsk"]["value"] is None,
                        json.dumps(final["pendingAsk"], default=str),
                    )
                )
                transcript_a = snapshots[0]["projections"]["transcript"]["value"]
                transcript_b = snapshots[1]["projections"]["transcript"]["value"]
                checks.append(
                    (
                        "snapshot_transcript_equal",
                        transcript_a == transcript_b
                        and len(transcript_a["messages"]) == 1,
                        f"messages={len(transcript_a['messages'])}",
                    )
                )
                reader.join(timeout=0.6)
                checks.append(
                    (
                        "unaccepted_stream_gets_nothing",
                        "frame" not in stray,
                        json.dumps(stray.get("frame"), default=str)[:200],
                    )
                )
        harness.close()
    except Exception:
        checks.append(("probe_multi_tab_exception", False, traceback.format_exc()))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return checks


def main() -> int:
    started = time.perf_counter()
    probes = [
        ("crash_cold_read", probe_crash()),
        ("restart_tombstone", probe_restart_tombstone()),
        ("multi_tab_mux", probe_multi_tab()),
    ]
    payload_probes = []
    ok_all = True
    for name, checks in probes:
        normalized = [
            {"check": check, "ok": bool(ok), "detail": detail}
            for check, ok, detail in checks
        ]
        probe_ok = all(item["ok"] for item in normalized) and bool(normalized)
        ok_all = ok_all and probe_ok
        payload_probes.append(
            {"name": name, "status": "passed" if probe_ok else "failed",
             "checks": normalized}
        )
        print(f"{name}: {'passed' if probe_ok else 'failed'} "
              f"({sum(item['ok'] for item in normalized)}/{len(normalized)})", flush=True)

    artifact = {
        "stage": "V1-11a",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "provenance": provenance(),
        "status": "passed" if ok_all else "failed",
        "elapsedMs": int((time.perf_counter() - started) * 1000),
        "probes": payload_probes,
    }
    OUT.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"artifact: {OUT.relative_to(ROOT)} status={artifact['status']}")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
