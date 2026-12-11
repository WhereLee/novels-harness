"""Round A temp black-box probe C6/C7/C8 (final).

C8: route table scan + BOOKFRIEND_HARNESS env has no effect.
C7: delete 200, tombstone .deleted, GET/DELETE unknown 404, list/bootstrap skip,
    restart invisible, busy delete 409, delete-then-submit 404 (no resurrection).
C6: submit-vs-delete race no 500; open_runtime vs end_replace exclusion;
    clear_pending_asks after delete. TEMP-only state.
"""
import json, os, shutil, subprocess, sys, tempfile, threading, time, textwrap
from pathlib import Path

REPO = Path(r"C:\Users\lrs\Desktop\btxt\v2")
sys.path.insert(0, str(REPO / "src"))
from fastapi import FastAPI
from starlette.testclient import TestClient
from bookfriend.app.runtime import Library, ProductionHarness, SessionBusy
from bookfriend.app.routes import create_production_router
from bookfriend.server import create_harness_router

TMP = Path(tempfile.mkdtemp(prefix="c678f-"))
RES = []
def rec(name, ok, detail=""):
    RES.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (" | " + detail if detail else ""))

src_book = REPO / "data/library/射雕英雄传-20261207190821"
dst = TMP / "library"; dst.mkdir()
book_id = src_book.name
shutil.copytree(src_book, dst / book_id, ignore=shutil.ignore_patterns("knowledge", "memory", "sessions", "book_map.db"))
lib = Library(dst)

def boot():
    h = ProductionHarness(lib, data_root=TMP / "harness")
    h.bootstrap()
    app = FastAPI()
    app.include_router(create_production_router(h))
    app.include_router(create_harness_router(h.service))
    return h, app, TestClient(app)

# ---- C8 ----
h0, app0, c0 = boot()
routes = sorted({(r.path, tuple(sorted(getattr(r, "methods", ()) or ()))) for r in app0.routes})
OLD = {"/api/books/{book_id}/sessions": {"GET", "POST"},
       "/api/sessions/{session_id}": {"GET", "DELETE"},
       "/api/sessions/{session_id}/context": {"GET"},
       "/api/sessions/{session_id}/compact": {"POST"},
       "/api/sessions/{session_id}/cancel": {"POST"},
       "/api/sessions/{session_id}/messages": {"POST"},
       "/api/sessions/{session_id}/turns/{turn_id}/stream": {"GET"}}
hits = [(p, sorted(m & OLD[p])) for p, m in routes if p in OLD]
rec("C8 no old chat endpoints", not hits, f"hits={hits}")

code = textwrap.dedent('''
import os, sys
sys.path.insert(0, r"C:\\Users\\lrs\\Desktop\\btxt\\v2\\src")
os.environ["BOOKFRIEND_HARNESS"] = "1"
from bookfriend.app.runtime import Library, ProductionHarness
from pathlib import Path
lib = Library(Path(sys.argv[1]) / "lib-env")
lib.create_record(title="env")
h = ProductionHarness(lib, data_root=Path(sys.argv[1]) / "h-env")
print("SESS", len(h.book_sessions(lib.list()[0].id)))
''')
r = subprocess.run([sys.executable, "-c", code, str(TMP)], capture_output=True, text=True,
                   env={k: v for k, v in os.environ.items() if k != "RUN_LIVE_LLM"})
rec("C8 BOOKFRIEND_HARNESS=1 no alternate path", r.returncode == 0 and "SESS 0" in r.stdout,
    f"rc={r.returncode} out={r.stdout.strip()[:80]} err={r.stderr.strip()[-160:]}")

# ---- C7 lifecycle ----
harness, app, client = boot()
sid = harness.create_session(book_id, title="life")["id"]
rec("C7 create+GET 200", client.get(f"/api/harness/sessions/{sid}").status_code == 200)

# busy delete
codes = {}
def post():
    try:
        codes["post"] = client.post(f"/api/harness/sessions/{sid}/messages", json={"text": "进行中"}).status_code
    except Exception as exc:
        codes["post"] = type(exc).__name__
t = threading.Thread(target=post); t.start(); time.sleep(0.05)
rd = client.delete(f"/api/harness/sessions/{sid}")
codes["delete"] = rd.status_code
t.join(timeout=40)
rec("C7 busy delete 409", rd.status_code == 409, f"codes={codes} body={rd.text[:60]}")
rec("C6 race no 500", all(x != 500 for x in codes.values()), str(codes))
client.post(f"/api/harness/sessions/{sid}/cancel")
time.sleep(0.4)
r = client.delete(f"/api/harness/sessions/{sid}")
rec("C7 delete after cancel 200", r.status_code == 200, f"status={r.status_code}")
rec("C7 GET deleted 404", client.get(f"/api/harness/sessions/{sid}").status_code == 404)
rec("C7 DELETE unknown 404", client.delete(f"/api/harness/sessions/{sid}").status_code == 404)
rec("C7 list skips deleted", all(x.get("id") != sid for x in harness.book_sessions(book_id)))
rec("C7 bootstrap skips deleted", sid not in json.dumps(harness.bootstrap(), ensure_ascii=False))
sess_dir = TMP / "harness" / "harness" / "sessions"
rec("C7 tombstone .deleted", (sess_dir / f"{sid}.deleted").exists(), str([p.name for p in sess_dir.iterdir()]))
rec("C7 no plain jsonl left", not (sess_dir / f"{sid}.jsonl").exists())
r = client.post(f"/api/harness/sessions/{sid}/messages", json={"text": "复活?"})
rec("C7 submit-after-delete 404", r.status_code == 404, f"status={r.status_code}")
rec("C7 no file recreated", set(p.name for p in sess_dir.iterdir()) == {f"{sid}.deleted"},
    str([p.name for p in sess_dir.iterdir()]))
h2, app2, c2 = boot()
rec("C7 restart: invisible + 404", all(x.get("id") != sid for x in h2.book_sessions(book_id))
    and c2.get(f"/api/harness/sessions/{sid}").status_code == 404)

# ---- C6 replace window (clean) ----
s2 = harness.create_session(book_id, title="window"); sid2 = s2["id"]
token = harness.begin_replace(book_id)
blocked = None
try:
    harness.open_runtime(sid2).close(); blocked = False
except SessionBusy:
    blocked = True
except Exception as exc:
    blocked = type(exc).__name__
harness.end_replace(book_id)
rec("C6 open_runtime blocked in replace", token == "" and blocked is True, f"token={token!r} blocked={blocked}")
ok_after = True
try:
    harness.open_runtime(sid2).close()
except Exception:
    ok_after = False
rec("C6 open_runtime ok after end_replace", ok_after)

# ---- C6 clear_pending_asks after delete ----
s3 = harness.create_session(book_id, title="clr"); sid3 = s3["id"]
harness.delete_session(sid3)
try:
    n = harness.clear_pending_asks(book_id)
    rec("C6 clear_pending_asks after delete", True, f"cleared={n}")
except Exception as exc:
    rec("C6 clear_pending_asks after delete", False, f"{type(exc).__name__}: {exc}")

print("SUMMARY:", json.dumps({"total": len(RES), "passed": sum(1 for _, ok, _ in RES if ok),
                              "failed": [n for n, ok, _ in RES if not ok]}, ensure_ascii=False))
print("TMP:", TMP)
sys.exit(1 if [n for n, ok, _ in RES if not ok] else 0)
