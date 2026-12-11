"""Round A independent C1/C2 parity sweep over the 95 archived legacy sessions.

Compares old read face (re-implemented from 9b3aaa6 spec) with new durable
events/projection. Data files are the retained archive; no builder code used.
"""
import json, re, sys, tempfile, glob, os
from pathlib import Path

REPO = Path(r"C:\Users\lrs\Desktop\btxt\v2")
sys.path.insert(0, str(REPO / "src"))
from bookfriend.app.legacy import LegacySession, import_session
from bookfriend.harness.session.jsonl import JsonlSessionPersistence
from bookfriend.harness.projection import default_registry
from bookfriend.library import BookRecord
from bookfriend.evidence import (spans_from_tool_trace, mark_quoted,
                                 rank_spans_for_answer, citations_from_spans)

QUOTE_RE = re.compile(r"[“\"「『]([^”\"」』\n]*?)[”\"」』]")
def extract_quoted(a, m=8):
    return list(dict.fromkeys(x.group(1).strip() for x in QUOTE_RE.finditer(a)
                              if m <= len(x.group(1).strip()) <= 200))

def is_current(r, fp, fb):
    if not fp: return True
    f = str(r.get("corpus_fingerprint") or fb or "")
    return bool(f and f == fp)

def old_messages(records, fp, fb):
    out, start = [], 0
    for i, r in enumerate(records):
        if r.get("type") not in ("turn", "compaction"): continue
        h = r.get("history")
        if isinstance(h, list) and h and is_current(r, fp, fb):
            out, start = [x for x in h if isinstance(x, dict)], i + 1
    for r in records[start:]:
        if r.get("type") != "turn": continue
        if r.get("status") in ("cancelled", "error") or not is_current(r, fp, fb): continue
        q = str(r.get("question", "")).strip(); a = str(r.get("answer", "")).strip()
        if q: out.append({"role": "user", "content": q})
        if a: out.append({"role": "assistant", "content": a})
        elif isinstance(r.get("ask"), dict) and r["ask"].get("question"):
            out.append({"role": "assistant", "content": str(r["ask"]["question"])})
    return out

def old_cits(turns, fp, fb):
    res = []
    for t in turns:
        if t.get("status") in ("cancelled", "error"): res.append([]); continue
        tf = str(t.get("corpus_fingerprint") or fb or "")
        if fp and tf != fp: res.append([]); continue
        s = t.get("citations")
        if isinstance(s, list) and s: res.append(s); continue
        spans = spans_from_tool_trace(t.get("tool_trace", []))
        a = str(t.get("answer", ""))
        if a: spans = mark_quoted(spans, extract_quoted(a))
        res.append(citations_from_spans(rank_spans_for_answer(spans, a, limit=12), text_limit=500))
    return res

def text_of(c):
    if isinstance(c, str): return c
    return "".join(str(b.get("text") or "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text")

arch = REPO / "data/backups/sessions-cleanup-20261210-232830/sessions"
metas = sorted(arch.glob("*.json"))
stats = {"rows": 0, "msgs_diff": [], "cit_diff": [], "turn_diff": [], "ans_diff": [],
         "pend_diff": [], "title_diff": [], "missing_log": 0}
for mp in metas:
    try:
        meta = json.loads(mp.read_text(encoding="utf-8"))
    except Exception:
        continue
    sid = meta.get("id") or mp.stem
    lp = arch / f"{sid}.jsonl"
    records = []
    if lp.exists():
        for line in lp.read_text(encoding="utf-8").splitlines():
            try: records.append(json.loads(line))
            except Exception: pass
    else:
        stats["missing_log"] += 1
    fp = meta.get("corpus_fingerprint", ""); fb = meta.get("corpus_fingerprint", "")
    tmp = Path(tempfile.mkdtemp(prefix="sweep-")); (tmp / "b").mkdir()
    rec = BookRecord(id=str(meta.get("book_id") or "b"), title="B", corpus_fingerprint=fp); rec._root = tmp / "b"
    leg = LegacySession(session_id=sid, book_id=str(meta.get("book_id") or "b"),
                        meta=meta, records=records, log_path=None)
    p = JsonlSessionPersistence(tmp / "log")
    import_session(p, leg, rec, backup_root=None)
    h = p.open(sid)
    snap = default_registry().snapshot(h.session)
    evs = list(h.session.events); h.close()
    stats["rows"] += 1

    turns = [r for r in records if r.get("type") == "turn"]
    om = [(m["role"], m["content"]) for m in old_messages(records, fp, fb)]
    nm = [(m["message"]["role"], text_of(m["message"].get("content")))
          for m in (snap.get("transcript") or {}).get("messages", [])]
    if om != nm: stats["msgs_diff"].append(sid)

    oc = old_cits(turns, fp, fb)
    nc = {}
    for e in evs:
        if e.type == "citation/attached":
            d = e.data or {}
            nc[int(d.get("turn") or 0)] = d.get("rawCitations") or d.get("citations") or []
    for e in evs:
        if e.type == "legacy/turn":
            d = e.data or {}
            t = int(d.get("turn") or 0)
            if t not in nc and d.get("citations"):
                nc[t] = d["citations"]
    if any(oc[i] != nc.get(i + 1, []) for i in range(len(oc))):
        stats["cit_diff"].append(sid)

    n_turns = sum(1 for e in evs if e.type == "turn/start")
    if n_turns != len(turns): stats["turn_diff"].append((sid, len(turns), n_turns))
    old_ans = sum(1 for t in turns if t.get("status") not in ("cancelled", "error"))
    new_ans = sum(1 for e in evs if e.type == "turn/end"
                  and (e.data or {}).get("reason", {}).get("kind") not in ("aborted", "error"))
    if old_ans != new_ans: stats["ans_diff"].append((sid, old_ans, new_ans))
    if (snap.get("pendingAsk") or None) != (meta.get("pending_ask") or None):
        stats["pend_diff"].append(sid)
    if (snap.get("sessionList") or {}).get("title") != meta.get("title"):
        stats["title_diff"].append(sid)

print(json.dumps({k: (v if not isinstance(v, list) else v[:8]) for k, v in stats.items()},
                 ensure_ascii=False, indent=1))
print("counts:", {k: len(v) for k, v in stats.items() if isinstance(v, list)})
