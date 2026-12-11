"""Round A black-box probe: C5 snapshot-only dangling turn (spec: design 6.2, D-69/D-76).

Fixture is an old JSONL meta/records pair built per old SessionStore (9b3aaa6 spec):
turn_start without a closing turn + turn_snapshot carrying visible fields.
Expectations from contract C5 / design 6.2 / D-76:
 - import must NOT forge turn/start or user/assistant messages for the dangling turn
 - text/state kept only in ignorable legacy/pending-turn
 - export writes back turn_start + turn_snapshot with full snapshot fields
 - pending_ask scan == meta
"""
import json, os, shutil, sys, tempfile
from pathlib import Path

REPO = Path(r"C:\Users\lrs\Desktop\btxt\v2")
sys.path.insert(0, str(REPO / "src"))

from bookfriend.app.legacy import LegacySession, import_session, export_session
from bookfriend.harness.session.jsonl import JsonlSessionPersistence
from bookfriend.library import BookRecord

FP = "fp-c5"
TMP = Path(tempfile.mkdtemp(prefix="c5-"))
root = TMP / "newlog"
root.mkdir()
persistence = JsonlSessionPersistence(root)
record = BookRecord(id="book-c5", title="B", corpus_fingerprint=FP)
record._root = TMP / "book-c5"
record._root.mkdir(parents=True)

meta = {
    "id": "s-c5",
    "book_id": "book-c5",
    "title": "dangling",
    "created_at": "2026-12-01T00:00:00+00:00",
    "updated_at": "2026-12-01T00:10:00+00:00",
    "pending_ask": "要不要继续？",
    "message_count": 0,
    "answered_count": 0,
    "corpus_fingerprint": FP,
}
snapshot_fields = {
    "status": "running",
    "status_text": "在翻书",
    "text": "半截草稿",
    "reasoning": "思考",
    "process": [{"stage": "retrieval", "detail": "search_text"}],
    "last_event_seq": 42,
    "elapsed_ms": 1234,
}
records = [
    {"ts": "2026-12-01T00:01:00+00:00", "type": "turn_start", "turn_id": "t-dang",
     "question": "问题甲", "corpus_fingerprint": FP},
    {"ts": "2026-12-01T00:02:00+00:00", "type": "turn_snapshot", "turn_id": "t-dang",
     **snapshot_fields},
]
legacy = LegacySession(session_id="s-c5", book_id="book-c5", meta=meta, records=records, log_path=None)
ok = import_session(persistence, legacy, record, backup_root=None)
print("imported:", ok)

new_log = root / "s-c5.jsonl"
events = [json.loads(l) for l in new_log.read_text(encoding="utf-8").splitlines() if l.strip()]
types = [e.get("type") for e in events]
print("event types:", types)
print("forged turn/start:", types.count("turn/start"))
print("visible user/message:", types.count("user/message"),
      "assistant/message:", types.count("assistant/message"))

legacy_pending = [e for e in events if e.get("type") == "legacy/pending-turn"]
print("legacy/pending-turn count:", len(legacy_pending))
if legacy_pending:
    data = legacy_pending[0].get("data") or {}
    snap = data.get("snapshot") or {}
    lost = [k for k in snapshot_fields if k not in snap]
    print("lost snapshot fields on import:", lost)

asks = [e for e in events if e.get("type") in ("ask/request", "ask/resolved")]
print("ask events:", [(e["type"], (e.get("data") or {}).get("question")) for e in asks])

out = TMP / "export"
out.mkdir()
info = export_session(persistence, "s-c5", record, out)
print("export info:", info)
exp = out / "s-c5.jsonl"
exp_records = [json.loads(l) for l in exp.read_text(encoding="utf-8").splitlines() if l.strip()]
print("exported types:", [r.get("type") for r in exp_records])
starts = [r for r in exp_records if r.get("type") == "turn_start"]
snaps = [r for r in exp_records if r.get("type") == "turn_snapshot"]
print("exported turn_start:", len(starts), "turn_snapshot:", len(snaps))
if snaps:
    s = snaps[0]
    missing = [k for k in snapshot_fields if s.get(k) != snapshot_fields[k]]
    print("snapshot field mismatch:", [(k, s.get(k), snapshot_fields[k]) for k in missing])
    print("turn_id ok:", s.get("turn_id") == "t-dang")
exp_meta = out / "s-c5.json"
if exp_meta.exists():
    m = json.loads(exp_meta.read_text(encoding="utf-8"))
    print("exported meta pending_ask:", m.get("pending_ask"),
          "active_turn_id:", m.get("active_turn_id"),
          "active_status:", m.get("active_status"))
print("TMP:", TMP)
