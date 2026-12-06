from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .book import Book
from .config import (
    DEFAULT_RUNS_ROOT,
    get_data_root,
    get_model,
    get_provider_config,
    load_env,
)
from .harness import Harness

Q1 = "你认为《射雕英雄传》中设定比较好的武功/武学是什么？"
Q2 = "推荐一个《射雕英雄传》中的角色。"

DEFAULT_MODELS = ["mimo-flash", "mimo-pro", "deepseek-flash"]


def _run_id(alias: str, run_index: int) -> str:
    return f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{alias}-r{run_index}"


def run_one(
    alias: str,
    run_index: int,
    *,
    q1: str = Q1,
    q2: str | None = Q2,
    runs_root: Path = DEFAULT_RUNS_ROOT,
) -> dict[str, Any]:
    load_env()
    model = get_model(alias)
    provider = get_provider_config(model.provider)
    if not provider.api_key:
        raise RuntimeError(f"{alias} 缺少 API key（provider={model.provider}）")
    book = Book(get_data_root(), "射雕英雄传")
    run_id = _run_id(alias, run_index)
    run_dir = runs_root / run_id
    harness = Harness(
        book,
        model,
        provider,
        run_dir,
        run_id,
        max_steps=int(os.environ.get("AGENT_MAX_STEPS", "100")),
        max_tool_calls=int(os.environ.get("AGENT_MAX_TOOL_CALLS", "80")),
        token_budget=int(os.environ.get("AGENT_TOKEN_BUDGET", "8000000")),
    )
    if q2 is None:
        return harness.run_single(q1)
    return harness.run_pair(q1, q2)


def run_experiment(
    *,
    models: list[str] | None = None,
    runs_per_model: int = 2,
    q1: str = Q1,
    q2: str = Q2,
    runs_root: Path = DEFAULT_RUNS_ROOT,
) -> dict[str, Any]:
    aliases = models or DEFAULT_MODELS
    runs_root.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "models": aliases,
        "runs_per_model": runs_per_model,
        "questions": {"q1": q1, "q2": q2},
        "runs": [],
    }
    for alias in aliases:
        for run_index in range(1, runs_per_model + 1):
            print(f"[run] {alias} #{run_index}", flush=True)
            try:
                result = run_one(
                    alias,
                    run_index,
                    q1=q1,
                    q2=q2,
                    runs_root=runs_root,
                )
                summary["runs"].append(
                    {
                        "run_id": result["run_id"],
                        "model": alias,
                        "run": run_index,
                        "status": result["status"],
                        "usage": result["usage"],
                        "answer1": result.get("a1", {}).get("answer", ""),
                        "answer2": (
                            (result.get("a2") or {}).get("answer", "")
                            if result.get("a2")
                            else ""
                        ),
                    }
                )
                print(
                    f"[done] {result['run_id']} status={result['status']} "
                    f"tokens={result['usage']['prompt_tokens']}+"
                    f"{result['usage']['completion_tokens']}",
                    flush=True,
                )
            except Exception as exc:
                print(f"[error] {alias} #{run_index}: {exc}", flush=True)
                summary["runs"].append(
                    {
                        "model": alias,
                        "run": run_index,
                        "status": "error",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
            (runs_root / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            time.sleep(1.0)
    summary["finished_at"] = datetime.now().isoformat(timespec="seconds")
    (runs_root / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary
