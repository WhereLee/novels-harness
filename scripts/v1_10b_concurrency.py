#!/usr/bin/env python3
"""C6/C7 evidence: barrier schedules, interleaving timelines and tombstone.

Runs script-owned probes (no builder pytest imports) for the critical races,
plus the focused regression tests as a second layer. The artifact records each
schedule, the observed interleaving, and the outcome.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evidence_provenance import provenance as _provenance  # noqa: E402

from bookfriend.app.runtime import (  # noqa: E402
    ProductionHarness,
    SessionBusy,
)
from bookfriend.library import BookRecord  # noqa: E402

OUT = ROOT / "docs" / "harness-v1" / "V1-10b-concurrency.json"
TEST_FILE = "tests/test_app_v1_10b_runtime.py"

CASES = [
    "test_submit_rejected_while_delete_closes_runtime",
    "test_deleting_gate_blocks_writers_and_clear",
    "test_clear_pending_asks_appends_resolution",
    "test_clear_and_journal_import_serialize",
    "test_end_replace_keeps_guard_until_close",
    "test_submit_rejected_while_replace_guard_held",
    "test_concurrent_journal_import_of_legacy",
    "test_delete_refuses_running_turn",
    "test_delete_is_tombstoned_and_survives_bootstrap",
    "test_tombstone_hides_unlinked_session_row",
    "test_book_sessions_skips_session_removed_during_read",
    "test_journal_missing_after_delete_race_raises_keyerror",
    "test_journal_refuses_import_while_session_deleting",
]


class _Library:
    def __init__(self, record: BookRecord) -> None:
        self.record = record

    def list(self) -> list[BookRecord]:
        return [self.record]

    def get(self, book_id: str) -> BookRecord | None:
        return self.record if book_id == self.record.id else None


def _new_harness(root: Path) -> tuple[ProductionHarness, BookRecord]:
    record = BookRecord(
        id="book-1", title="测试书", corpus_fingerprint="fp-1"
    ).bind(root / "library" / "book-1")
    record.sessions_dir.mkdir(parents=True, exist_ok=True)
    return ProductionHarness(_Library(record), data_root=root / "data"), record


def _probe_submit_vs_delete(root: Path) -> dict:
    harness, record = _new_harness(root)
    session_id = harness.create_session(record.id)["id"]
    observations: list[str] = []
    started = threading.Event()
    release = threading.Event()

    class SlowRuntime:
        busy = False

        def __init__(self) -> None:
            self.record = record
            self.session = SimpleNamespace(id=session_id)

        def close(self) -> None:
            observations.append("delete:runtime.close.enter")
            started.set()
            release.wait(2)
            observations.append("delete:runtime.close.exit")

    harness._runtimes[session_id] = SlowRuntime()  # type: ignore[assignment]
    worker = threading.Thread(
        target=harness.delete_session, args=(session_id,)
    )
    worker.start()
    assert started.wait(2)
    observations.append("delete:gate.held")
    try:
        harness.submit(session_id, "删除中提交")
        observations.append("submit:accepted")
        busy = False
    except SessionBusy:
        observations.append("submit:session-busy")
        busy = True
    finally:
        release.set()
        worker.join(5)
    observations.append(
        "delete:file.exists=" + str(harness.persistence.path(session_id).is_file())
    )
    passed = busy and not harness.persistence.path(session_id).is_file()
    return {
        "name": "submit_vs_delete",
        "schedule": "delete holds _deleting/_lock; worker blocks in runtime.close; submit runs",
        "observations": observations,
        "status": "passed" if passed else "failed",
    }


def _probe_open_vs_replace(root: Path) -> dict:
    harness, record = _new_harness(root)
    session_id = harness.create_session(record.id)["id"]
    observations: list[str] = []
    started = threading.Event()
    release = threading.Event()

    class SlowRuntime:
        busy = False

        def __init__(self) -> None:
            self.record = record
            self.session = SimpleNamespace(id=session_id)

        def close(self) -> None:
            observations.append("replace:runtime.close.enter")
            started.set()
            release.wait(2)
            observations.append("replace:runtime.close.exit")

    harness._runtimes[session_id] = SlowRuntime()  # type: ignore[assignment]
    assert harness.begin_replace(record.id) == ""
    worker = threading.Thread(
        target=harness.end_replace, args=(record.id,)
    )
    worker.start()
    assert started.wait(2)
    observations.append("replace:guard.held")
    outcomes = []
    for action in ("open_runtime", "submit"):
        try:
            if action == "open_runtime":
                harness.open_runtime(session_id)
            else:
                harness.submit(session_id, "替换中提交")
            outcomes.append(action + ":accepted")
        except SessionBusy:
            outcomes.append(action + ":session-busy")
    release.set()
    worker.join(5)
    observations.extend(outcomes)
    passed = all(item.endswith("session-busy") for item in outcomes)
    return {
        "name": "open_runtime_vs_end_replace",
        "schedule": "begin_replace + end_replace blocks in runtime.close; open_runtime/submit run",
        "observations": observations,
        "status": "passed" if passed else "failed",
    }


def _probe_clear_vs_delete(root: Path) -> dict:
    harness, record = _new_harness(root)
    session_id = harness.create_session(record.id)["id"]
    handle = harness.persistence.open(session_id, access="write")
    try:
        handle.session.append("turn/start", {"turn": 1, "turn_id": "t1"})
        handle.session.append(
            "ask/request", {"question": "追问", "options": []}
        )
        handle.session.flush()
    finally:
        handle.close()
    observations = []
    harness._deleting.add(session_id)
    observations.append("deleting:gate.held")
    observations.append("clear:count=" + str(harness.clear_pending_asks(record.id)))
    harness._deleting.discard(session_id)
    observations.append("deleting:gate.released")
    observations.append("clear:count=" + str(harness.clear_pending_asks(record.id)))
    handle = harness.persistence.open(session_id, access="read")
    try:
        types = [event.type for event in handle.session.events]
    finally:
        handle.close()
    observations.append("last.event=" + types[-1])
    passed = (
        observations[1] == "clear:count=0"
        and observations[3] == "clear:count=1"
        and types[-1] == "ask/resolved"
    )
    return {
        "name": "clear_pending_asks_vs_delete",
        "schedule": "clear while _deleting is held, then after release",
        "observations": observations,
        "status": "passed" if passed else "failed",
    }


def _probe_tombstone_restart(root: Path) -> dict:
    harness, record = _new_harness(root)
    session_id = harness.create_session(record.id)["id"]
    observations = []
    assert harness.delete_session(session_id) is True
    observations.append("delete:true")
    observations.append(
        "tombstone.exists="
        + str(harness.persistence.path(session_id).with_suffix(".deleted").is_file())
    )
    observations.append(
        "list.count=" + str(len(harness.book_sessions(record.id)))
    )
    try:
        harness.journal_entries(session_id)
        observations.append("journal:ok")
        journal_ok = False
    except KeyError:
        observations.append("journal:keyerror")
        journal_ok = True
    restarted = ProductionHarness(_Library(record), data_root=root / "data")
    restarted.bootstrap()
    observations.append(
        "restart.list.count=" + str(len(restarted.book_sessions(record.id)))
    )
    try:
        restarted.journal_entries(session_id)
        observations.append("restart.journal:ok")
        restart_ok = False
    except KeyError:
        observations.append("restart.journal:keyerror")
        restart_ok = True
    observations.append(
        "unknown.delete=" + str(restarted.delete_session("missing"))
    )
    passed = (
        journal_ok
        and restart_ok
        and observations[2] == "list.count=0"
        and observations[4] == "restart.list.count=0"
        and observations[-1] == "unknown.delete=False"
    )
    return {
        "name": "tombstone_restart_invisibility",
        "schedule": "delete -> list/journal -> bootstrap new harness -> list/journal/unknown",
        "observations": observations,
        "status": "passed" if passed else "failed",
    }


def _probe_journal_import_vs_delete(root: Path) -> dict:
    import bookfriend.app.runtime as runtime_module

    harness, record = _new_harness(root)
    session_id = "late-delete"
    (record.sessions_dir / f"{session_id}.jsonl").write_text(
        "", encoding="utf-8"
    )
    (record.sessions_dir / f"{session_id}.json").write_text(
        json.dumps(
            {
                "id": session_id,
                "title": "晚到",
                "created_at": "2026-12-11T00:00:00Z",
                "corpus_fingerprint": "fp-1",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    observations: list[str] = []
    started = threading.Event()
    release = threading.Event()
    original = runtime_module.import_session

    def slow_import(*args, **kwargs):
        observations.append("journal:import.enter")
        started.set()
        release.wait(2)
        result = original(*args, **kwargs)
        observations.append("journal:import.exit")
        return result

    runtime_module.import_session = slow_import
    errors: list[BaseException] = []

    def read_journal() -> None:
        try:
            harness.journal_entries(session_id)
            observations.append("journal:ok")
        except BaseException as error:  # noqa: BLE001 - evidence capture
            errors.append(error)
            observations.append("journal:" + type(error).__name__)

    worker = threading.Thread(target=read_journal)
    worker.start()
    try:
        assert started.wait(2)
        deleter = threading.Thread(
            target=harness.delete_session, args=(session_id,)
        )
        deleter.start()
        observations.append("delete:started")
        release.set()
        worker.join(5)
        deleter.join(5)
    finally:
        runtime_module.import_session = original
    exists = harness.persistence.path(session_id).is_file()
    tombstone = harness.persistence.path(session_id).with_suffix(
        ".deleted"
    ).is_file()
    observations.append(f"final:exists={exists},tombstone={tombstone}")
    passed = (not exists) and tombstone and (
        not errors or isinstance(errors[0], KeyError)
    )
    return {
        "name": "journal_import_vs_delete",
        "schedule": "journal enters import under _lock; delete waits; import releases; delete unlinks",
        "observations": observations,
        "status": "passed" if passed else "failed",
    }


def _probe_clear_vs_import(root: Path) -> dict:
    import bookfriend.app.runtime as runtime_module

    harness, record = _new_harness(root)
    session_id = "legacy-pending"
    (record.sessions_dir / f"{session_id}.jsonl").write_text(
        "", encoding="utf-8"
    )
    (record.sessions_dir / f"{session_id}.json").write_text(
        json.dumps(
            {
                "id": session_id,
                "title": "晚到追问",
                "created_at": "2026-12-11T00:00:00Z",
                "corpus_fingerprint": "fp-1",
                "pending_ask": {"question": "追问", "options": []},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    observations: list[str] = []
    started = threading.Event()
    release = threading.Event()
    calls: list[int] = []
    original = runtime_module.import_session

    def slow_import(*args, **kwargs):
        calls.append(1)
        observations.append("clear:import.enter")
        started.set()
        release.wait(2)
        result = original(*args, **kwargs)
        observations.append("clear:import.exit")
        return result

    runtime_module.import_session = slow_import
    cleared: dict[str, int] = {}
    journal: dict = {}
    try:
        worker = threading.Thread(
            target=lambda: cleared.update(
                {"count": harness.clear_pending_asks(record.id)}
            )
        )
        worker.start()
        assert started.wait(2)
        observations.append("journal:read.start")
        reader = threading.Thread(
            target=lambda: journal.update(
                harness.journal_entries(session_id)
            )
        )
        reader.start()
        release.set()
        worker.join(5)
        reader.join(5)
    finally:
        runtime_module.import_session = original
    handle = harness.persistence.open(session_id, access="read")
    try:
        types = [event.type for event in handle.session.events]
    finally:
        handle.close()
    observations.extend(
        [
            "events.import=" + str(types.count("legacy/import")),
            "events.request=" + str(types.count("ask/request")),
            "events.resolved=" + str(types.count("ask/resolved")),
            "import.calls=" + str(len(calls)),
            "journal.count=" + str(journal.get("count")),
        ]
    )
    passed = (
        cleared.get("count") == 1
        and journal.get("count") == 0
        and types.count("legacy/import") == 1
        and types.count("ask/request") == 1
        and types.count("ask/resolved") == 1
        and len(calls) == 1
    )
    return {
        "name": "clear_pending_asks_vs_import",
        "schedule": "clear imports under _import_lock (blocked); journal read contends; single import+resolution",
        "observations": observations,
        "status": "passed" if passed else "failed",
    }


def _run_pytest_cases() -> dict:
    available = Path(TEST_FILE).read_text(encoding="utf-8")
    results = []
    for name in CASES:
        if f"def {name}(" not in available:
            results.append({"case": name, "status": "missing"})
            continue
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
                "detail": tail[0] if tail else "",
            }
        )
    passed = sum(1 for item in results if item["status"] == "passed")
    return {
        "collected": len(CASES),
        "executed": len([item for item in results if item["status"] != "missing"]),
        "passed": passed,
        "failed": len(results) - passed,
        "cases": results,
    }


def main() -> int:
    probes = []
    with tempfile.TemporaryDirectory(prefix="v1_10b_concurrency_") as tmp:
        root = Path(tmp)
        for index, probe in enumerate(
            (
                _probe_submit_vs_delete,
                _probe_open_vs_replace,
                _probe_clear_vs_delete,
                _probe_tombstone_restart,
                _probe_journal_import_vs_delete,
                _probe_clear_vs_import,
            )
        ):
            probes.append(probe(root / f"p{index}"))
    pytest_result = _run_pytest_cases()
    probes_ok = all(item["status"] == "passed" for item in probes)
    ok = probes_ok and pytest_result["failed"] == 0
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provenance": _provenance(),
        "status": "passed" if ok else "failed",
        "probes": probes,
        "pytest": pytest_result,
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"concurrency status={payload['status']} probes={sum(1 for p in probes if p['status']=='passed')}/{len(probes)} "
        f"pytest={pytest_result['passed']}/{pytest_result['collected']} -> {OUT}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
