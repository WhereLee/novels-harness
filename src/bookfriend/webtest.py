from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .runner import RUNS_ROOT, _new_agent, _result_dict
from .session import SessionStore

WEB_QUESTIONS = [
    "新修版和连载版对降龙十八掌的设定有什么差异？",
    "网上说左右互搏必须心性纯净，原文支持吗？",
]


def run_web_question(
    question: str,
    *,
    run_dir: Path,
    alias: str = "mimo-flash",
) -> dict[str, Any]:
    agent = _new_agent(alias)
    state = {
        "goal": "核实版本差异或网上说法，把外部资料和本地原文分开。",
        "todos": [
            "先用 web_search 查外部资料",
            "再回本地原文核实",
            "分开陈述两边",
            "不确定就标不确定",
        ],
        "web_required": True,
        "turn_rule": (
            "这道题涉及版本差异/网上说法。先用 web_search 查外部资料，"
            "最多 2 次，每次 query 尽量具体；再用本地原文核实。"
            "外部说法和原文分开说。"
        ),
        "note": "联网结果只作线索；书内事实回原文。",
    }
    result = agent.run_question(
        question,
        state=state,
        max_tool_calls=10,
        thinking="disabled",
        verify=False,
    )
    task_dir = run_dir / f"q{len(list(run_dir.glob('q*'))) + 1}"
    task_dir.mkdir(parents=True, exist_ok=True)
    SessionStore(task_dir / "session.jsonl").append(result, state=state)
    payload = {
        "question": question,
        "result": _result_dict(result),
    }
    (task_dir / "result.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines = [
        "# Web test",
        "",
        f"**问题**：{question}",
        "",
        result.answer,
        "",
        f"- 耗时：{result.elapsed_ms / 1000:.1f}s",
        f"- usage：`{json.dumps(result.usage, ensure_ascii=False)}`",
        f"- 工具：{', '.join(item['tool'] for item in result.tool_trace) or '-'}",
    ]
    (task_dir / "answer.md").write_text("\n".join(lines), encoding="utf-8")
    return payload


def run_all_web_tests(alias: str = "mimo-flash") -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = RUNS_ROOT / "webtests" / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "model": alias,
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "tests": [],
    }
    for index, question in enumerate(WEB_QUESTIONS, 1):
        print(f"[webtest] {index}: {question}", flush=True)
        summary["tests"].append(
            run_web_question(question, run_dir=run_dir, alias=alias)
        )
    summary["finished_at"] = datetime.now().isoformat(timespec="seconds")
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return run_dir
