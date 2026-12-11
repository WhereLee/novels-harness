"""Round A temp C1 parity probe (spec-only corrections over the frozen suite).

Differences vs frozen probe_c1/probe_sweep:
 - answered metric reads turn/end data.reason.kind (the payload shape observed in
   the frozen sweep and in durable logs); probe_c1 reads data.kind and misflags.
 - covers all 98 retained sessions in one run: 3 active + 95 cleanup archive.
Old read face re-implemented from git 9b3aaa6 spec (session.py messages(),
server.py _answered_count, agent.py extract_quoted_texts).
"""
import json, re, sys, tempfile
from pathlib import Path

REPO = Path(r"C:\Users\lrs\Desktop\btxt\v2")
sys.path.insert(0, str(REPO / "src"))
from bookfriend.app.legacy import LegacySession, import_session, read_legacy_sessions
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

def check(label, sid, meta, records):
    fp = ""  # book fingerprint supplied by caller via meta fallback below
    return  # replaced below

def parity_rows(items):
    stats = {"sessions": 0, "msgs_diff": [], "cit_diff": [], "turn_diff": [], "ans_diff": [],
             "pend_diff": [], "title_diff": [], "status_diff": []}
    for meta, records, book_fp in items:
        sid = str(meta.get("id"))
        fb = str(meta.get("corpus_fingerprint") or "")
        tmp = Path(tempfile.mkdtemp(prefix="c1b-"))
        (tmp / "b").mkdir()
        rec = BookRecord(id=str(meta.get("book_id") or "b"), title="B",
                         corpus_fingerprint=book_fp or fb)
        rec._root = tmp / "b"
        leg = LegacySession(session_id=sid, book_id=str(meta.get("book_id") or "b"),
                            meta=meta, records=records, log_path=None)
        p = JsonlSessionPersistence(tmp / "log")
        import_session(p, leg, rec, backup_root=None)
        h = p.open(sid)
        snap = default_registry().snapshot(h.session)
        evs = list(h.session.events); h.close()
        stats["sessions"] += 1
        active_fp = book_fp or fb

        turns = [r for r in records if r.get("type") == "turn"]
        om = [(m["role"], m["content"]) for m in old_messages(records, active_fp, fb)]
        nm = [(m["message"]["role"], text_of(m["message"].get("content")))
              for m in (snap.get("transcript") or {}).get("messages", [])]
        if om != nm: stats["msgs_diff"].append(sid)

        oc = old_cits(turns, active_fp, fb)
        nc = {}
        for e in evs:
            if e.type == "citation/attached":
                d = e.data or {}
                nc[int(d.get("turn") or 0)] = d.get("rawCitations") or d.get("citations") or []
        for e in evs:
            if e.type == "legacy/turn":
                d = e.data or {}
                t = int(d.get("turn") or 0)
                if t not in nc and d.get("citations"): nc[t] = d["citations"]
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
        old_active = bool(meta.get("active_turn_id") or meta.get("active_status"))
        new_status = (snap.get("sessionList") or {}).get("status")
        if old_active and new_status == "completed":
            stats["status_diff"].append((sid, meta.get("active_status"), new_status))
    return stats

REPO_BOOK = REPO / "data/library/射雕英雄传-20261207190821"
book = json.loads((REPO_BOOK / "book.json").read_text(encoding="utf-8"))
book_fp = book.get("corpus_fingerprint", "")
rec = BookRecord(id=book["id"], title=book["title"], corpus_fingerprint=book_fp)
rec._root = REPO_BOOK
items = []
for leg in read_legacy_sessions(rec):
    items.append((leg.meta, leg.records, book_fp))
arch = REPO / "data/backups/sessions-cleanup-20261210-232830/sessions"
for mp in sorted(arch.glob("*.json")):
    try: meta = json.loads(mp.read_text(encoding="utf-8"))
    except Exception: continue
    sid = meta.get("id") or mp.stem
    lp = arch / f"{sid}.jsonl"
    records = []
    if lp.exists():
        for line in lp.read_text(encoding="utf-8").splitlines():
            try: records.append(json.loads(line))
            except Exception: pass
    items.append((meta, records, ""))

stats = parity_rows(items)
print(json.dumps({"sessions": stats["sessions"],
                  "diffs": {k: len(v) for k, v in stats.items() if k != "sessions" and isinstance(v, list)},
                  "detail": {k: v[:5] for k, v in stats.items() if k != "sessions" and isinstance(v, list) and v}},
                 ensure_ascii=False, indent=1))
failed = any(
    stats[k] for k in stats if k != "sessions" and isinstance(stats[k], list)
)
sys.exit(1 if failed else 0)
