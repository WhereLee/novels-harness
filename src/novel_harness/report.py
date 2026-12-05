from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _citations_md(citations: list[dict[str, Any]]) -> str:
    if not citations:
        return "_无引用_"
    lines = []
    for citation in citations:
        checked = "✓" if citation.get("quote_verified") else "?"
        lines.append(
            f"- {checked} 第{citation.get('chapter')}章 "
            f"{citation.get('lines')}：{citation.get('quote')}"
        )
    return "\n".join(lines)


def build_report(
    summary_path: Path,
    result_dir: Path,
    output_path: Path,
) -> Path:
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    lines: list[str] = [
        "# 小说 Harness 实验报告",
        "",
        f"- started: {summary.get('started_at')}",
        f"- finished: {summary.get('finished_at', '')}",
        f"- models: {', '.join(summary.get('models', []))}",
        f"- runs per model: {summary.get('runs_per_model')}",
        "",
        "## 总览",
        "",
        "| 模型 | 轮次 | 状态 | prompt tokens | completion tokens | 工具调用 | 耗时(s) | 引用(验证/总数) |",
        "| --- | ---: | --- | ---: | ---: | ---: | ---: | --- |",
    ]

    results: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
    for run in summary.get("runs", []):
        run_id = run.get("run_id", "")
        result_path = result_dir / run_id / "result.json"
        result = None
        if result_path.is_file():
            result = json.loads(result_path.read_text(encoding="utf-8"))
        results.append((run, result))
        usage = (result or {}).get("usage") or run.get("usage") or {}
        citations = []
        if result:
            for key in ("a1", "a2"):
                citations.extend((result.get(key) or {}).get("citations") or [])
        verified = sum(1 for c in citations if c.get("quote_verified"))
        lines.append(
            f"| {run.get('model')} | {run.get('run')} | {run.get('status')} | "
            f"{usage.get('prompt_tokens', 0)} | {usage.get('completion_tokens', 0)} | "
            f"{usage.get('tool_calls', 0)} | "
            f"{round((usage.get('elapsed_ms') or 0) / 1000, 1)} | "
            f"{verified}/{len(citations)} |"
        )

    for run, result in results:
        lines.extend(
            [
                "",
                f"## {run.get('model')} · run {run.get('run')}",
                "",
                f"- run_id: `{run.get('run_id')}`",
                f"- status: `{run.get('status')}`",
            ]
        )
        if not result:
            lines.append(f"- error: {run.get('error', 'missing result.json')}")
            continue

        for key, question_key, label in (
            ("a1", "q1", "Q1"),
            ("a2", "q2", "Q2"),
        ):
            answer = result.get(key) or {}
            if not answer:
                continue
            lines.extend(
                [
                    "",
                    f"### {label}",
                    "",
                    f"> {result.get(question_key)}",
                    "",
                    f"**evidence**: {answer.get('evidence_level') or '-'}",
                    "",
                    answer.get("answer", ""),
                    "",
                    "**引用**",
                    "",
                    _citations_md(answer.get("citations") or []),
                ]
            )

        web1 = result.get("web1") or {}
        web2 = result.get("web2") or {}
        lines.extend(
            [
                "",
                "**运行信息**",
                "",
                f"- web sources: Q1={len(web1.get('sources') or [])}, "
                f"Q2={len(web2.get('sources') or [])}",
                f"- web used: Q1={web1.get('web_used')}, Q2={web2.get('web_used')}",
                f"- usage: `{json.dumps(result.get('usage') or {}, ensure_ascii=False)}`",
            ]
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path
