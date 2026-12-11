"""Round A independent C1 parity check on the 3 active retained sessions.

Old read-face is re-implemented here from the frozen spec
(git show 9b3aaa6:src/bookfriend/session.py messages(), server.py _turn_citations,
_answered_count, agent.py extract_quoted_texts). New read face is observed only
through public projection + durable events.
"""
import json, re, sys, tempfile
from pathlib import Path

REPO = Path(r"C:\Users\lrs\Desktop\btxt\v2")
sys.path.insert(0, str(REPO / "src"))

from bookfriend.app.legacy import read_legacy_sessions, import_session
from bookfriend.harness.session.jsonl import JsonlSessionPersistence
from bookfriend.harness.projection import default_registry
from bookfriend.library import BookRecord
from bookfriend.evidence import (spans_from_tool_trace, mark_quoted,
                                 rank_spans_for_answer, citations_from_spans)

QUOTE_RE = re.compile(r"[“\"「『]([^”\"」』\n]*?)[”\"」』]")

def extract_quoted(answer, min_len=8):
    out = []
    for m in QUOTE_RE.finditer(answer):
        q = m.group(1).strip()
        if min_len <= len(q) <= 200 and q not in out:
            out.append(q)
    return out

def is_current(rec, fp, fallback):
    if not fp:
        return True
    f = str(rec.get("corpus_fingerprint") or fallback or "")
    return bool(f and f == fp)

def old_messages(records, fp, fallback):
    out, start = [], 0
    for i, r in enumerate(records):
        if r.get("type") not in ("turn", "compaction"):
            continue
        h = r.get("history")
        if isinstance(h, list) and h and is_current(r, fp, fallback):
            out, start = [x for x in h if isinstance(x, dict)], i + 1
    for r in records[start:]:
        if r.get("type") != "turn":
            continue
        if r.get("status") in ("cancelled", "error") or not is_current(r, fp, fallback):
            continue
        q = str(r.get("question", "")).strip()
        a = str(r.get("answer", "")).strip()
        if q:
            out.append({"role": "user", "content": q})
        if a:
            out.append({"role": "assistant", "content": a})
        elif isinstance(r.get("ask"), dict) and r["ask"].get("question"):
            out.append({"role": "assistant", "content": str(r["ask"]["question"])})
    return out

def old_turn_citations(turns, fp, fallback, book_fp):
    res = []
    for t in turns:
        if t.get("status") in ("cancelled", "error"):
            res.append([]); continue
        turn_fp = str(t.get("corpus_fingerprint") or fallback or "")
        if book_fp and turn_fp != book_fp:
            res.append([]); continue
        stored = t.get("citations")
        if isinstance(stored, list) and stored:
            res.append(stored); continue
        spans = spans_from_tool_trace(t.get("tool_trace", []))
        answer = str(t.get("answer", ""))
        if answer:
            spans = mark_quoted(spans, extract_quoted(answer))
        res.append(citations_from_spans(rank_spans_for_answer(spans, answer, limit=12), text_limit=500))
    return res

def text_of(content):
    if isinstance(content, str):
        return content
    return "".join(str(b.get("text") or "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")

bookdir = REPO / "data/library/射雕英雄传-20261207190821"
book = json.loads((bookdir / "book.json").read_text(encoding="utf-8"))
rec = BookRecord(id=book["id"], title=book["title"], corpus_fingerprint=book.get("corpus_fingerprint", ""))
rec._root = bookdir

legacies = read_legacy_sessions(rec)
print("legacy sessions:", len(legacies))
for leg in legacies:
    meta = leg.meta
    tmp = Path(tempfile.mkdtemp(prefix="c1-"))
    (tmp / "book").mkdir()
    r2 = BookRecord(id=book["id"], title=book["title"], corpus_fingerprint=book.get("corpus_fingerprint", ""))
    r2._root = tmp / "book"
    p = JsonlSessionPersistence(tmp / "log")
    import_session(p, leg, r2, backup_root=None)
    h = p.open(leg.session_id)
    snap = default_registry().snapshot(h.session)
    evs = list(h.session.events)
    h.close()

    turns = [r for r in leg.records if r.get("type") == "turn"]
    fp = book.get("corpus_fingerprint", "")
    fallback = meta.get("corpus_fingerprint", "")
    om = old_messages(leg.records, fp, fallback)
    nm = [(m["message"]["role"], text_of(m["message"].get("content")))
          for m in (snap.get("transcript") or {}).get("messages", [])]
    om2 = [(m["role"], m["content"]) for m in om]
    msgs_ok = om2 == nm

    oldc = old_turn_citations(turns, fp, fallback, fp)
    newc = {}
    for e in evs:
        if e.type == "citation/attached":
            d = e.data or {}
            newc[int(d.get("turn") or 0)] = d.get("rawCitations") or d.get("citations") or []
    cit_ok = True
    cit_detail = []
    for idx, oc in enumerate(oldc, 1):
        nc = newc.get(idx, [])
        if oc != nc:
            cit_ok = False
            cit_detail.append((idx, len(oc), len(nc)))

    answered = sum(1 for t in turns if t.get("status") not in ("cancelled", "error"))
    etypes = [e.type for e in evs]
    new_answered = etypes.count("turn/end") - sum(
        1 for e in evs if e.type == "turn/end" and (e.data or {}).get("reason", {}).get("kind") in ("aborted", "error"))
    new_turns = etypes.count("turn/start")
    pa = snap.get("pendingAsk")
    print(json.dumps({
        "session": leg.session_id, "records": len(leg.records), "turns": len(turns),
        "msgs_ok": msgs_ok, "old_msgs": len(om2), "new_msgs": len(nm),
        "citations_ok": cit_ok, "cit_mismatch": cit_detail,
        "turns_ok": new_turns == len(turns), "new_turns": new_turns,
        "answered_ok": new_answered == answered, "new_answered": new_answered, "old_answered": answered,
        "pending_ok": (pa or None) == (meta.get("pending_ask") or None),
        "title_ok": (snap.get("sessionList") or {}).get("title") == meta.get("title"),
    }, ensure_ascii=False))
    if not msgs_ok:
        for a, b in zip(om2, nm):
            if a != b:
                print("  first msg diff:", a, "!=", b); break
        print("  old:", om2[:6]); print("  new:", nm[:6])
