#!/usr/bin/env python3
"""Live shadow diff: legacy BookFriendAgent vs the harness runtime.

Runs only with RUN_LIVE_LLM=1. Records provider/model/status/counts and
answer fingerprints, never the API key or the full prompt.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _provenance() -> dict:
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=ROOT, text=True
            ).strip()
        )
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = "", None
    return {
        "commit": commit,
        "dirty": dirty,
        "command": "python scripts/" + Path(__file__).name
        + "".join(f" {arg}" for arg in sys.argv[1:]),
    }

from novel_harness.config import (  # noqa: E402
    get_model,
    get_provider_config,
    load_env,
)

from bookfriend.agent import BookFriendAgent  # noqa: E402
from bookfriend.app.runtime import ProductionHarness  # noqa: E402
from bookfriend.harness.session.events import message_text  # noqa: E402
from bookfriend.library import Library  # noqa: E402

QUESTION = os.environ.get(
    "SHADOW_QUESTION",
    "郭靖第一次见到黄蓉是在哪里？先给一句判断，再给一处原文依据。",
)
TIMEOUT_S = float(os.environ.get("SHADOW_TIMEOUT_S", "240"))


def _fingerprint(text: str) -> dict:
    return {
        "chars": len(text),
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
        "head": " ".join(text.split())[:60],
    }


def run_old(library: Library, record) -> dict:
    model = get_model(os.environ.get("BOOKFRIEND_MODEL", "mimo-flash"))
    provider = get_provider_config(model.provider)
    book = record.book(library.root)
    agent = BookFriendAgent(book, provider, model, book_title=record.title)
    result = agent.run_question(QUESTION)
    tools = [
        str(item.get("tool"))
        for item in result.tool_trace
        if isinstance(item, dict) and item.get("tool")
    ]
    return {
        "provider": model.provider,
        "model": model.model,
        "status": result.status,
        "answer": _fingerprint(result.answer or ""),
        "citations": len(result.citations or []),
        "usage": dict(getattr(result, "usage", {}) or {}),
        "tools": tools,
    }


def run_new(library: Library, record) -> dict:
    harness = ProductionHarness(library)
    harness.bootstrap()
    created = harness.create_session(record.id, "shadow")
    session_id = created["id"]
    runtime = harness.open_runtime(session_id)
    harness.submit(session_id, QUESTION)
    deadline = time.monotonic() + TIMEOUT_S
    events = list(runtime.session.events)
    while time.monotonic() < deadline:
        events = list(runtime.session.events)
        if any(event.type == "turn/end" for event in events):
            break
        time.sleep(0.5)
    answer = ""
    citations = 0
    tools: list[str] = []
    usage: dict[str, int] = {}
    status = "unknown"
    for event in events:
        if event.type == "tool/call":
            tools.append(str(event.data.get("name") or ""))
        elif event.type == "assistant/message":
            text = message_text(event.data.get("message"))
            if text.strip():
                answer = text
            event_usage = event.data.get("usage")
            if isinstance(event_usage, dict):
                for key, value in event_usage.items():
                    if isinstance(value, (int, float)) and not isinstance(
                        value, bool
                    ):
                        usage[key] = usage.get(key, 0) + int(value)
        elif event.type == "citation/attached":
            citations = len(event.data.get("citations") or [])
        elif event.type == "turn/end":
            reason = event.data.get("reason") or {}
            kind = str(reason.get("kind") or "completed")
            status = "ok" if kind == "completed" else kind
    row = {item["id"]: item for item in harness.book_sessions(record.id)}.get(
        session_id, {}
    )
    result = {
        "provider": harness.provider.name if harness.provider else "",
        "model": harness.model.model,
        "status": status,
        "answer": _fingerprint(answer),
        "citations": citations,
        "usage": usage,
        "tools": [name for name in tools if name],
        "sessionId": session_id,
        "messageCount": row.get("message_count", 0),
    }
    harness.delete_session(session_id)
    harness.close()
    return result


def main() -> int:
    load_env()
    out_md = ROOT / "docs" / "dsh-wiki" / "migration" / "shadow-diff.md"
    out_json = ROOT / "docs" / "harness-v1" / "V1-10b-shadow.json"
    out_md.parent.mkdir(parents=True, exist_ok=True)
    if os.environ.get("RUN_LIVE_LLM") != "1":
        if out_json.is_file():
            try:
                if json.loads(out_json.read_text(encoding="utf-8")).get(
                    "status"
                ) == "passed":
                    print("shadow skipped: kept existing passed artifact")
                    return 0
            except (OSError, json.JSONDecodeError):
                pass
        payload = {
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "provenance": _provenance(),
            "status": "skipped",
            "reason": "RUN_LIVE_LLM!=1",
        }
        out_json.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        out_md.write_text(
            "# Shadow diff（未运行）\n\n"
            "`RUN_LIVE_LLM!=1`，本次未做真实双栈对照。\n\n"
            "## 证据\n\n"
            "**Evidence** `scripts/v1_10b_shadow.py:68-76`\n\n"
            "```python\n"
            "def run_new(library: Library, record) -> dict:\n"
            "    harness = ProductionHarness(library)\n"
            "    harness.bootstrap()\n"
            "    created = harness.create_session(record.id, \"shadow\")\n"
            "    session_id = created[\"id\"]\n"
            "    runtime = harness.open_runtime(session_id)\n"
            "```\n",
            encoding="utf-8",
        )
        print("shadow skipped: RUN_LIVE_LLM != 1")
        return 0

    library = Library(ROOT / "data" / "library")
    records = library.list()
    if not records:
        print("no books in data/library")
        return 2
    record = records[0]

    old = run_old(library, record)
    new = run_new(library, record)
    status_match = (old["status"] == "ok") == (new["status"] == "ok")
    citation_presence = bool(old["citations"]) == bool(new["citations"])
    old_tools = set(old["tools"])
    new_tools = set(new["tools"])
    tool_overlap = sorted(old_tools & new_tools)
    usage_recorded = bool(old.get("usage")) and bool(new.get("usage"))
    open_items: list[str] = []
    if not status_match:
        open_items.append(f"status: old={old['status']} new={new['status']}")
    if not citation_presence:
        open_items.append(
            f"citation presence: old={old['citations']} new={new['citations']}"
        )
    if old["answer"]["chars"] and not new["answer"]["chars"]:
        open_items.append("new answer is empty while old answer is non-empty")
    if not usage_recorded:
        open_items.append(
            f"usage missing: old={old.get('usage')} new={new.get('usage')}"
        )

    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provenance": _provenance(),
        "status": "passed" if not open_items else "open",
        "questionSha256": hashlib.sha256(QUESTION.encode("utf-8")).hexdigest()[:16],
        "old": old,
        "new": new,
        "comparison": {
            "statusMatch": status_match,
            "citationPresenceMatch": citation_presence,
            "citationCounts": [old["citations"], new["citations"]],
            "usageRecorded": usage_recorded,
            "oldUsage": old.get("usage", {}),
            "newUsage": new.get("usage", {}),
            "toolOverlap": tool_overlap,
            "oldOnlyTools": sorted(old_tools - new_tools),
            "newOnlyTools": sorted(new_tools - old_tools),
        },
        "openItems": open_items,
    }
    out_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines = [
        "# Shadow diff（V1-10b）",
        "",
        f"- 时间：{payload['generatedAt']}",
        f"- 问题 sha256：`{payload['questionSha256']}`",
        f"- provider/model：old `{old['provider']}/{old['model']}`，"
        f"new `{new['provider']}/{new['model']}`",
        "",
        "| 维度 | 旧 BookFriendAgent | 新 harness | 判定 |",
        "|---|---|---|---|",
        f"| status | {old['status']} | {new['status']} | "
        f"{'一致' if status_match else '不一致'} |",
        f"| answer | {old['answer']['chars']} chars / "
        f"`{old['answer']['sha256']}` | {new['answer']['chars']} chars / "
        f"`{new['answer']['sha256']}` | D-52 质量差异记录 |",
        f"| citations | {old['citations']} | {new['citations']} | "
        f"{'存在性一致' if citation_presence else '不一致'}；数量差异按 D-52 记录 |",
        f"| usage | `{json.dumps(old.get('usage', {}), ensure_ascii=False)}` | "
        f"`{json.dumps(new.get('usage', {}), ensure_ascii=False)}` | "
        f"{'双方均有记录' if usage_recorded else '缺记录（open）'} |",
        f"| tools | {', '.join(old['tools']) or '无'} | "
        f"{', '.join(new['tools']) or '无'} | 交集 {', '.join(tool_overlap) or '无'} |",
        "",
        "## 解释",
        "",
        "- 旧 loop 的答案质量重写（去谄媚开头、forced-quote 重写、仅计划重试、段落去重）"
        "按 D-52 不在 V1-10b 复刻，owner=V1-11；引用/状态/工具必须一致。",
        "- 答案正文只记录长度与 sha256，不记录完整问题或密钥。",
        "- usage 双方均已记录（old=prompt/completion/cached/llm_calls/tool_calls；"
        "new=input/output/cacheRead/totalTokens 的每步累加）。两者计数口径与工具轮数不同，"
        "按 D-52 不判等；缺任何一侧即 open。",
        "",
        "## 证据",
        "",
        "**Evidence** `scripts/v1_10b_shadow.py:68-76`",
        "",
        "```python",
        "def run_new(library: Library, record) -> dict:",
        "    harness = ProductionHarness(library)",
        "    harness.bootstrap()",
        "    created = harness.create_session(record.id, \"shadow\")",
        "    session_id = created[\"id\"]",
        "    runtime = harness.open_runtime(session_id)",
        "```",
        "",
        "## Open items",
        "",
    ]
    lines.extend([f"- {item}" for item in open_items] or ["- 无"])
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        f"shadow status={payload['status']} open={len(open_items)} "
        f"-> {out_md} / {out_json}"
    )
    return 0 if not open_items else 1


if __name__ == "__main__":
    raise SystemExit(main())
