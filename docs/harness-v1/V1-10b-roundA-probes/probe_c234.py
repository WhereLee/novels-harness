"""Round A black-box probes C2/C3/C4.

Fixtures are built strictly from the old JSONL spec (git show 9b3aaa6:src/bookfriend/session.py,
server.py append_compaction payload). Read face is observed only through public
harness projection (`default_registry.snapshot`) and exported legacy records.
"""
import json, sys, tempfile, shutil
from pathlib import Path

REPO = Path(r"C:\Users\lrs\Desktop\btxt\v2")
sys.path.insert(0, str(REPO / "src"))

from bookfriend.app.legacy import LegacySession, import_session, export_session
from bookfriend.harness.session.jsonl import JsonlSessionPersistence
from bookfriend.harness.projection import default_registry
from bookfriend.library import BookRecord

FP = "fp-current"
TS = "2026-12-01T00:%02d:00+00:00"

def mk(tmpname, meta_extra, records):
    tmp = Path(tempfile.mkdtemp(prefix=tmpname + "-"))
    root = tmp / "log"; root.mkdir()
    (tmp / "book").mkdir()
    rec = BookRecord(id="book", title="B", corpus_fingerprint=FP)
    rec._root = tmp / "book"
    meta = {"id": "s", "book_id": "book", "title": "T",
            "created_at": TS % 0, "updated_at": TS % 9,
            "pending_ask": None, "message_count": 0, "answered_count": 0,
            "corpus_fingerprint": FP}
    meta.update(meta_extra)
    legacy = LegacySession(session_id="s", book_id="book", meta=meta, records=records, log_path=None)
    p = JsonlSessionPersistence(root)
    import_session(p, legacy, rec, backup_root=None)
    return tmp, p, rec, legacy

def view(p):
    h = p.open("s")
    sess = h.session
    snap = default_registry().snapshot(sess)
    h.close()
    return snap, sess

def _text(content):
    if isinstance(content, str):
        return content
    parts = []
    for b in content or []:
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(str(b.get("text") or ""))
    return "".join(parts)

def transcript_msgs(snap):
    t = (snap.get("transcript") or {}).get("messages") or []
    return [(m.get("message", {}).get("role"), _text(m.get("message", {}).get("content"))[:24])
            for m in t]

def events(p):
    h = p.open("s")
    evs = list(h.session.events)
    h.close()
    return evs

print("========== C2 hidden turn fixture ==========")
c2_records = [
    {"ts": TS % 1, "type": "turn", "question": "Q1", "answer": "A1", "status": "ok",
     "citations": [{"chapter": 1, "line": 2, "end": 3, "text": "t1", "kind": "quote", "quote_hash": "h1"}],
     "corpus_fingerprint": FP, "tool_trace": [], "trace": []},
    {"ts": TS % 2, "type": "turn", "question": "Q2-HIDDEN", "answer": "A2-HIDDEN", "status": "cancelled",
     "ask": {"question": "ASK-CANCELLED", "options": ["y", "n"]},
     "citations": [{"chapter": 9, "line": 9, "end": 9, "text": "h", "kind": "quote", "quote_hash": "h2"}],
     "corpus_fingerprint": FP, "tool_trace": [], "trace": []},
    {"ts": TS % 3, "type": "turn", "question": "Q3-HIDDEN", "answer": "A3-HIDDEN", "status": "error",
     "corpus_fingerprint": FP, "tool_trace": [], "trace": []},
    {"ts": TS % 4, "type": "turn", "question": "Q4-STALE", "answer": "A4-STALE", "status": "ok",
     "corpus_fingerprint": "OTHER", "tool_trace": [], "trace": []},
    {"ts": TS % 5, "type": "turn", "question": "Q5", "answer": "", "status": "ask",
     "ask": {"question": "ASK-VISIBLE", "options": ["a"]},
     "corpus_fingerprint": FP, "tool_trace": [], "trace": []},
]
tmp2, p2, rec2, leg2 = mk("c2", {"pending_ask": {"question": "ASK-VISIBLE", "options": ["a"]}}, c2_records)
snap2, sess2 = view(p2)
print("transcript:", transcript_msgs(snap2))
print("pendingAsk:", snap2.get("pendingAsk"))
evs2 = events(p2)
print("event types:", [e.type for e in evs2])
legacy_turns = [e for e in evs2 if e.type == "legacy/turn"]
print("legacy/turn count:", len(legacy_turns))
for e in legacy_turns:
    d = e.data or {}
    print("  legacy/turn:", d.get("status"), repr(str(d.get("question"))[:12]))
asks = [e for e in evs2 if e.type in ("ask/request", "ask/resolved")]
print("ask events:", [(e.type, (e.data or {}).get("question")) for e in asks])
cites = [e for e in evs2 if e.type == "citation/attached"]
print("citation/attached count:", len(cites), [len((e.data or {}).get("citations") or []) for e in cites])
print("forged visible hidden text:", any("HIDDEN" in (c or "") for _, c in transcript_msgs(snap2)))
print("tmp:", tmp2)

print("========== C3 history anchor fixture ==========")
h1 = [{"role": "system", "content": "OLD-SUMMARY"},
      {"role": "user", "content": "OLD-Q"}, {"role": "assistant", "content": "OLD-A"}]
h2 = [{"role": "system", "content": "NEW-SUMMARY"},
      {"role": "user", "content": "Q2-FROM-HISTORY"},
      {"role": "assistant", "content": "A2-FROM-HISTORY"},
      {"role": "developer", "content": "DEV-LINE"}]
c3_records = [
    {"ts": TS % 1, "type": "turn", "question": "Q1", "answer": "A1", "status": "ok",
     "corpus_fingerprint": FP, "tool_trace": [], "trace": []},
    {"ts": TS % 2, "type": "compaction", "manual": True, "history": h1,
     "summary": "S1", "corpus_fingerprint": FP},
    {"ts": TS % 3, "type": "turn", "question": "Q2", "answer": "A2", "status": "ok",
     "history": h2, "corpus_fingerprint": FP, "tool_trace": [], "trace": []},
    {"ts": TS % 4, "type": "turn", "question": "Q3", "answer": "A3", "status": "ok",
     "corpus_fingerprint": FP, "tool_trace": [], "trace": []},
]
tmp3, p3, rec3, leg3 = mk("c3", {}, c3_records)
snap3, sess3 = view(p3)
print("transcript:", transcript_msgs(snap3))
evs3 = events(p3)
print("event types:", [e.type for e in evs3])
print("legacy/turn count:", sum(1 for e in evs3 if e.type == "legacy/turn"))
print("tmp:", tmp3)

print("========== C4 compaction export roundtrip ==========")
comp = {"ts": TS % 2, "type": "compaction", "manual": True,
        "history": h1, "before_tokens": 900, "after_tokens": 300,
        "covered_turns": 1, "kept_messages": 2, "dropped_messages": 3,
        "summary": "SUMMARY-TEXT", "summary_chars": 12, "mode": "llm",
        "model": "m", "usage": {"prompt_tokens": 5}, "error": "",
        "corpus_fingerprint": FP}
c4_records = [
    {"ts": TS % 1, "type": "turn", "question": "Q1", "answer": "A1", "status": "ok",
     "corpus_fingerprint": FP, "tool_trace": [], "trace": []},
    comp,
    {"ts": TS % 3, "type": "turn", "question": "Q2", "answer": "A2", "status": "ok",
     "corpus_fingerprint": FP, "tool_trace": [], "trace": []},
]
tmp4, p4, rec4, leg4 = mk("c4", {}, c4_records)
out = tmp4 / "export"; out.mkdir()
export_session(p4, "s", rec4, out)
exp = [json.loads(l) for l in (out / "s.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
exp_comp = [r for r in exp if r.get("type") == "compaction"]
print("exported compaction count:", len(exp_comp))
if exp_comp:
    diffs = {k: (exp_comp[0].get(k), comp.get(k)) for k in comp
             if k != "ts" and exp_comp[0].get(k) != comp.get(k)}
    print("compaction field diffs (exported, original):", diffs)
    print("history equal:", exp_comp[0].get("history") == comp["history"])
leg_comp = [e for e in events(p4) if e.type == "legacy/compaction"]
print("legacy/compaction events:", len(leg_comp),
      "data keys:", sorted((leg_comp[0].data or {}).keys()) if leg_comp else None)
# re-import exported legacy into a fresh persistence and compare read face + events of compaction
root2 = tmp4 / "log2"; root2.mkdir()
rec4b = BookRecord(id="book", title="B", corpus_fingerprint=FP)
rec4b._root = tmp4 / "book"
leg4b = LegacySession(session_id="s", book_id="book", meta=json.loads((out / "s.json").read_text(encoding="utf-8")),
                      records=exp, log_path=out / "s.jsonl")
p4b = JsonlSessionPersistence(root2)
import_session(p4b, leg4b, rec4b, backup_root=None)
snap4a, _ = view(p4)
snap4b, _ = view(p4b)
print("reimport transcript equal:", transcript_msgs(snap4a) == transcript_msgs(snap4b),
      transcript_msgs(snap4b))
print("tmp:", tmp4)
