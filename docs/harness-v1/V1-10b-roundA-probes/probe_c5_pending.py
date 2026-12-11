"""Round A temp black-box probe C5-extension: snapshot-only pending turn and
pending_ask scan consistency (dict form), export roundtrip.

Fixture built from old JSONL spec (9b3aaa6). Only public interfaces used.
"""
import json, sys, tempfile
from pathlib import Path

REPO = Path(r"C:\Users\lrs\Desktop\btxt\v2")
sys.path.insert(0, str(REPO / "src"))
from bookfriend.app.legacy import LegacySession, import_session, export_session
from bookfriend.harness.session.jsonl import JsonlSessionPersistence
from bookfriend.harness.projection import default_registry
from bookfriend.library import BookRecord

FP = "fp-c5"
TMP = Path(tempfile.mkdtemp(prefix="c5p-"))
(TMP / "b").mkdir()
RES = []
def rec(name, ok, detail=""):
    RES.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (" | " + detail if detail else ""))

PENDING = {"question": "要不要继续？", "options": ["继续", "停止"]}
meta = {"id": "s", "book_id": "book", "title": "t",
        "created_at": "2026-12-01T00:00:00+00:00", "updated_at": "2026-12-01T00:10:00+00:00",
        "pending_ask": PENDING, "message_count": 0, "answered_count": 0, "corpus_fingerprint": FP}
snap_fields = {"status": "running", "status_text": "在翻书", "text": "半截草稿",
               "reasoning": "思考", "process": [{"stage": "retrieval"}],
               "last_event_seq": 42, "elapsed_ms": 1234}
records = [
    {"ts": "2026-12-01T00:01:00+00:00", "type": "turn_start", "turn_id": "t-dang",
     "question": "问题甲", "corpus_fingerprint": FP},
    {"ts": "2026-12-01T00:02:00+00:00", "type": "turn_snapshot", "turn_id": "t-dang", **snap_fields},
]
record = BookRecord(id="book", title="B", corpus_fingerprint=FP)
record._root = TMP / "b"
p = JsonlSessionPersistence(TMP / "log")
ok = import_session(p, LegacySession(session_id="s", book_id="book", meta=meta, records=records, log_path=None),
                    record, backup_root=None)
rec("import ok", ok)

new_log = TMP / "log" / "s.jsonl"
events = [json.loads(l) for l in new_log.read_text(encoding="utf-8").splitlines() if l.strip()]
types = [e.get("type") for e in events]
rec("no forged turn/start", types.count("turn/start") == 0, str(types))
rec("no visible messages", types.count("user/message") == 0 and types.count("assistant/message") == 0)
pending_ev = [e for e in events if e.get("type") == "legacy/pending-turn"]
lost = [k for k in snap_fields if k not in ((pending_ev[0].get("data") or {}).get("snapshot") or {})] if pending_ev else list(snap_fields)
rec("legacy/pending-turn keeps snapshot fields", pending_ev and not lost, f"lost={lost}")

h = p.open("s")
snap = default_registry().snapshot(h.session)
h.close()
rec("pendingAsk == meta pending_ask", snap.get("pendingAsk") == PENDING, json.dumps(snap.get("pendingAsk"), ensure_ascii=False))
# Old read face: meta without active_turn_id/active_status reports idle; the
# snapshot record alone does not resurrect an active turn (Round A v2 note).
rec("session status matches old meta", (snap.get("sessionList") or {}).get("status") == "idle",
    str((snap.get("sessionList") or {}).get("status")))

out = TMP / "exp"; out.mkdir()
export_session(p, "s", record, out)
exp = [json.loads(l) for l in (out / "s.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
starts = [r for r in exp if r.get("type") == "turn_start"]
snaps = [r for r in exp if r.get("type") == "turn_snapshot"]
rec("export turn_start+turn_snapshot", len(starts) == 1 and len(snaps) == 1, f"{[r.get('type') for r in exp]}")
rec("export snapshot fields intact", bool(snaps) and all(snaps[0].get(k) == v for k, v in snap_fields.items()),
    str([(k, snaps[0].get(k), v) for k, v in snap_fields.items() if snaps[0].get(k) != v]) if snaps else "no snapshot")
em = json.loads((out / "s.json").read_text(encoding="utf-8"))
rec("export pending_ask preserved", em.get("pending_ask") == PENDING, json.dumps(em.get("pending_ask"), ensure_ascii=False))
rec("export active turn fields", em.get("active_turn_id") == "t-dang" and em.get("active_status") == "running",
    f"{em.get('active_turn_id')}/{em.get('active_status')}")

print("SUMMARY:", json.dumps({"total": len(RES), "passed": sum(1 for _, ok, _ in RES if ok),
                              "failed": [n for n, ok, _ in RES if not ok]}, ensure_ascii=False))
print("TMP:", TMP)
sys.exit(1 if [n for n, ok, _ in RES if not ok] else 0)
