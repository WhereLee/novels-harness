from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from novel_harness.book import Book
from novel_harness.config import (
    PROJECT_ROOT,
    get_data_root,
    get_model,
    get_provider_config,
    load_env,
)

from .agent import BookFriendAgent, QuestionResult
from .session import SessionStore

RUNS_ROOT = PROJECT_ROOT / "runs" / "bookfriend"
BOOK_NAME = "射雕英雄传"

PAIR = (
    "你认为《射雕英雄传》中设定比较好的武功/武学是什么？",
    "推荐一个《射雕英雄传》中的角色。",
)

SINGLES = [
    "黄蓉第一次出场时的形象",
    "评价一下黄药师",
    "郭靖曾和欧阳锋约定，欧阳锋不伤害黄蓉，郭靖饶他几次命，请找出这些情节",
    "郭靖真的是傻小子吗",
]


def _corpus_info() -> dict[str, Any]:
    """记录本次基准实际用的语料与记忆来源。

    CLI 基准与线上服务读的不是同一套数据（CLI 读 NOVEL_DATA_ROOT，
    服务读 data/library），不记录的话跑分无法自证测的是什么。
    """
    data_root = get_data_root()
    memory_root = PROJECT_ROOT / "data" / "book_memory"
    return {
        "data_root": str(data_root),
        "book_root": str(data_root / BOOK_NAME),
        "memory_root": str(memory_root),
        "memory_cards": {
            name: (memory_root / name).is_file()
            for name in ("chapter_map.json", "characters.json", "scenes.json")
        },
    }


def _new_agent(alias: str = "mimo-flash") -> BookFriendAgent:
    load_env()
    model = get_model(alias)
    provider = get_provider_config(model.provider)
    if not provider.api_key:
        raise RuntimeError(f"{alias} 缺少 API key")
    book = Book(get_data_root(), BOOK_NAME)
    return BookFriendAgent(
        book,
        provider,
        model,
        max_steps=80,
        max_tool_calls=60,
        time_budget_s=900.0,
        temperature=0.5,
        memory_root=PROJECT_ROOT / "data" / "book_memory",
    )


def _result_dict(result: QuestionResult) -> dict[str, Any]:
    return {
        "question": result.question,
        "answer": result.answer,
        "status": result.status,
        "elapsed_ms": result.elapsed_ms,
        "usage": result.usage,
        "tool_trace": result.tool_trace,
        "trace": result.trace,
        "error": result.error,
        "corpus": _corpus_info(),
    }


def _write_answer(path: Path, title: str, result: QuestionResult) -> None:
    lines = [
        f"# {title}",
        "",
        f"**问题**：{result.question}",
        "",
        f"**状态**：{result.status}",
        f"**耗时**：{result.elapsed_ms / 1000:.1f}s",
        f"**usage**：`{json.dumps(result.usage, ensure_ascii=False)}`",
        "",
        result.answer,
        "",
        "## 工具轨迹",
        "",
    ]
    for item in result.tool_trace:
        lines.append(
            f"- `{item.get('tool')}` {json.dumps(item.get('args'), ensure_ascii=False)}"
        )
    lines += ["", "## 时间线", "", "| ts(ms) | event | step/tool | ms | tokens | context |", "| ---: | --- | --- | ---: | --- | ---: |"]
    for event in result.trace:
        if event.get("event") not in ("llm_end", "tool_end"):
            continue
        tokens = ""
        if event.get("event") == "llm_end":
            tokens = (
                f"{event.get('prompt_tokens', 0)}+"
                f"{event.get('completion_tokens', 0)}"
            )
            if event.get("reasoning_tokens"):
                tokens += f" (reasoning {event['reasoning_tokens']})"
        lines.append(
            f"| {event.get('ts_ms', 0)} | {event.get('event')} | "
            f"{event.get('tool') or event.get('step')} | "
            f"{event.get('elapsed_ms', 0)} | {tokens} | "
            f"{event.get('context_chars', '')} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_single(
    question: str,
    *,
    task_id: str,
    run_dir: Path,
    alias: str = "mimo-flash",
) -> QuestionResult:
    agent = _new_agent(alias)
    result = agent.run_question(question)
    task_dir = run_dir / task_id
    task_dir.mkdir(parents=True, exist_ok=True)
    SessionStore(task_dir / "session.jsonl").append(result)
    payload = _result_dict(result)
    (task_dir / "result.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (task_dir / "trace.json").write_text(
        json.dumps(result.trace, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_answer(task_dir / "answer.md", task_id, result)
    return result


def run_pair(
    *,
    run_dir: Path,
    alias: str = "mimo-flash",
) -> tuple[QuestionResult, QuestionResult]:
    q1, q2 = PAIR
    agent = _new_agent(alias)
    first = agent.run_question(q1)
    second = agent.run_question(q2, history=first.history)
    task_dir = run_dir / "pair"
    task_dir.mkdir(parents=True, exist_ok=True)
    session = SessionStore(task_dir / "session.jsonl")
    session.append(first)
    session.append(second)
    payload = {
        "q1": _result_dict(first),
        "q2": _result_dict(second),
        "total": {
            "elapsed_ms": first.elapsed_ms + second.elapsed_ms,
            "usage": {
                key: first.usage.get(key, 0) + second.usage.get(key, 0)
                for key in ("prompt_tokens", "completion_tokens", "llm_calls", "tool_calls", "web_calls")
            },
        },
    }
    (task_dir / "result.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (task_dir / "trace.json").write_text(
        json.dumps(
            {"q1": first.trace, "q2": second.trace},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    lines = [
        "# pair",
        "",
        f"## Q1\n\n{first.question}\n\n{first.answer}\n\n"
        f"- 耗时：{first.elapsed_ms / 1000:.1f}s\n"
        f"- usage：`{json.dumps(first.usage, ensure_ascii=False)}`\n",
        f"## Q2\n\n{second.question}\n\n{second.answer}\n\n"
        f"- 耗时：{second.elapsed_ms / 1000:.1f}s\n"
        f"- usage：`{json.dumps(second.usage, ensure_ascii=False)}`\n",
    ]
    (task_dir / "answer.md").write_text("\n".join(lines), encoding="utf-8")
    return first, second


def run_all(alias: str = "mimo-flash") -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = RUNS_ROOT / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "model": alias,
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "tasks": [],
    }

    print("[task] pair", flush=True)
    q1, q2 = run_pair(run_dir=run_dir, alias=alias)
    summary["tasks"].append(
        {
            "task": "pair",
            "q1": _result_dict(q1),
            "q2": _result_dict(q2),
            "total": {
                "elapsed_ms": q1.elapsed_ms + q2.elapsed_ms,
                "usage": {
                    key: q1.usage.get(key, 0) + q2.usage.get(key, 0)
                    for key in ("prompt_tokens", "completion_tokens", "llm_calls", "tool_calls", "web_calls")
                },
            },
        }
    )
    print(
        f"[done] pair q1={q1.elapsed_ms/1000:.1f}s q2={q2.elapsed_ms/1000:.1f}s",
        flush=True,
    )

    for index, question in enumerate(SINGLES, 1):
        task_id = f"single{index}"
        print(f"[task] {task_id}: {question}", flush=True)
        result = run_single(
            question,
            task_id=task_id,
            run_dir=run_dir,
            alias=alias,
        )
        summary["tasks"].append(
            {"task": task_id, "result": _result_dict(result)}
        )
        print(
            f"[done] {task_id} status={result.status} "
            f"{result.elapsed_ms/1000:.1f}s "
            f"tokens={result.usage['prompt_tokens']}+{result.usage['completion_tokens']}",
            flush=True,
        )

    summary["finished_at"] = datetime.now().isoformat(timespec="seconds")
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return run_dir
