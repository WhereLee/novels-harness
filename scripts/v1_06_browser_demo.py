#!/usr/bin/env python3
"""S9 browser wiring proof: real uvicorn mux + a minimal browser client."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import uvicorn
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from bookfriend.harness.api import HarnessSessionService
from bookfriend.harness.api.fastapi import create_app
from bookfriend.harness.session import Session, SessionHeader

PORT = 8765
SESSION_ID = "browser-demo"
TRACE_PATH = Path("docs/harness-v1/V1-06-browser-trace.jsonl")


class AppendBody(BaseModel):
    role: str
    text: str


DEMO_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>Harness mux demo</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 52rem; color: #1a202c; }
  #status { font-family: ui-monospace, monospace; background: #edf2f7; padding: .6rem .8rem; border-radius: 6px; }
  #counts { margin: .6rem 0 1rem; color: #4a5568; }
  .msg { padding: .45rem .7rem; margin: .35rem 0; border-left: 3px solid #a0aec0; background: #f7fafc; }
  .msg.user { border-color: #2b6cb0; }
  .msg.assistant { border-color: #2f855a; }
</style>
</head>
<body>
<h1>Harness WebSocket mux</h1>
<div id="status">connecting...</div>
<div id="counts"></div>
<div id="transcript"></div>
<script>
const state = {
  generation: 0, seq: 0, lastSeq: 0, applied: {}, frames: 0,
  repairs: 0, gapAfter: null, dropNext: false, dropped: null, ws: null,
};
window.__harness = state;
window.__dropNext = () => { state.dropNext = true; };

function render() {
  const transcript = state.applied.transcript || { messages: [] };
  const container = document.getElementById('transcript');
  container.innerHTML = '';
  for (const entry of transcript.messages) {
    const blocks = entry.message.content || [];
    const text = blocks.filter(b => b.type === 'text').map(b => b.text).join('');
    if (!text) continue;
    const div = document.createElement('div');
    div.className = 'msg ' + entry.message.role;
    div.textContent = entry.message.role + ': ' + text;
    container.appendChild(div);
  }
  document.getElementById('status').textContent =
    'state=live generation=' + state.generation + ' seq=' + state.seq +
    ' frames=' + state.frames + ' repairs=' + state.repairs +
    ' dropped=' + state.dropped;
  const list = state.applied.sessionList || {};
  document.getElementById('counts').textContent =
    'message_count=' + (list.message_count ?? '-') + ' title=' + (list.title ?? '-');
}

async function repair() {
  const url = '/api/harness/sessions/' + SESSION + '/pages?streamId=st1&generation=' +
    state.generation + '&afterSeq=' + state.lastSeq;
  const page = await (await fetch(url)).json();
  const covered = new Set(page.patches.map(p => p.key));
  for (const key of Object.keys(state.applied)) {
    if (!covered.has(key)) throw new Error('repair page missing ' + key);
  }
  for (const patch of page.patches) state.applied[patch.key] = patch.value;
  state.lastSeq = page.seq; state.seq = page.seq;
  state.repairs += 1; state.gapAfter = null;
  render();
}

function item(frame) {
  if (state.dropNext) { state.dropNext = false; state.dropped = frame.seq; return; }
  if (state.gapAfter !== null) throw new Error('item while gap');
  if (frame.seq <= state.lastSeq) return;
  if (frame.seq > state.lastSeq + 1) {
    state.gapAfter = state.lastSeq;
    repair().catch(e => {
      document.getElementById('status').textContent = 'repair error: ' + e.message;
    });
    return;
  }
  for (const patch of frame.patches) state.applied[patch.key] = patch.value;
  state.lastSeq = frame.seq; state.seq = frame.seq; state.frames += 1;
  render();
}

function connect() {
  const ws = new WebSocket('ws://' + location.host + '/api/remote.mux');
  state.ws = ws;
  ws.onopen = () => ws.send(JSON.stringify({ type: 'open', streamId: 'st1', sessionId: SESSION }));
  ws.onmessage = (event) => {
    const frame = JSON.parse(event.data);
    if (frame.type === 'open') {
      state.generation = frame.generation;
      ws.send(JSON.stringify({ type: 'accept', streamId: 'st1', generation: frame.generation, seq: frame.seq }));
      state.applied = {};
      for (const [key, entry] of Object.entries(frame.snapshot.projections)) {
        state.applied[key] = entry.value;
      }
      state.lastSeq = frame.seq; state.seq = frame.seq;
      render();
    } else if (frame.type === 'item') {
      item(frame);
    } else if (frame.type === 'end') {
      document.getElementById('status').textContent = 'ended: ' + frame.reason;
    } else if (frame.type === 'error') {
      document.getElementById('status').textContent = 'error: ' + frame.error.code;
    }
  };
}
window.__reconnect = () => { if (state.ws) state.ws.close(); connect(); };
connect();
</script>
</body>
</html>
"""


def build_app():
    session = Session(SessionHeader(id=SESSION_ID, created_at=0))
    session.append("turn/start", {"turn": 1}, time=0)
    session.append(
        "user/message",
        {
            "role": "user",
            "content": [{"type": "text", "text": "第一章 谁在敲门？"}],
        },
        time=0,
    )
    service = HarnessSessionService()
    service.register(session)
    steps = {"value": 1}
    trace_lock = threading.Lock()
    TRACE_PATH.write_text("", encoding="utf-8")

    def trace(direction: str, frame: dict) -> None:
        line = json.dumps(
            {"ts": int(time.time() * 1000), "direction": direction, "frame": frame},
            ensure_ascii=False,
        )
        with trace_lock:
            with TRACE_PATH.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")

    app = create_app(service, trace=trace)
    html = DEMO_HTML.replace("SESSION", json.dumps(SESSION_ID))

    @app.get("/demo", response_class=HTMLResponse)
    def demo() -> str:
        return html

    @app.post("/demo/append")
    def append(body: AppendBody) -> dict:
        if body.role == "user":
            event = session.append(
                "user/message",
                {
                    "role": "user",
                    "content": [{"type": "text", "text": body.text}],
                },
            )
        else:
            steps["value"] += 1
            event = session.append(
                "assistant/message",
                {
                    "turn": 1,
                    "step": steps["value"],
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": body.text}],
                        "source": {
                            "kind": "model",
                            "provider": "p",
                            "model": "m",
                        },
                    },
                    "stream": [],
                },
            )
        return {"seq": event.seq + 1}

    @app.get("/demo/state")
    def demo_state() -> dict:
        return service.snapshot(SESSION_ID)

    return app


def main() -> None:
    uvicorn.run(build_app(), host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
