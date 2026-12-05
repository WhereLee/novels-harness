from __future__ import annotations

import json
from pathlib import Path

runs_root = Path("runs")
summary = json.loads((runs_root / "summary.json").read_text(encoding="utf-8"))
lines = ["# 六组回答（按实验顺序）", ""]
for index, run in enumerate(summary["runs"], 1):
    run_id = run.get("run_id", "")
    result_path = runs_root / run_id / "result.json"
    lines += [
        f"## {index}. {run.get('model')} · run {run.get('run')}",
        "",
        f"- run_id: `{run_id}`",
        f"- status: `{run.get('status')}`",
    ]
    if not result_path.is_file():
        lines += ["", f"- error: {run.get('error', 'missing result')}", ""]
        continue
    result = json.loads(result_path.read_text(encoding="utf-8"))
    for key, question_key, label in (
        ("a1", "q1", "Q1"),
        ("a2", "q2", "Q2"),
    ):
        answer = result.get(key) or {}
        lines += [
            "",
            f"### {label}",
            "",
            f"> {result.get(question_key)}",
            "",
            f"**evidence**: {answer.get('evidence_level') or '-'}",
            "",
            answer.get("answer", ""),
        ]
        citations = answer.get("citations") or []
        verified = sum(1 for c in citations if c.get("quote_verified"))
        lines += [
            "",
            f"**引用**: {verified}/{len(citations)} 条通过原文逐字校验",
            "",
        ]
    usage = result.get("usage") or {}
    lines += [
        f"**usage**: prompt={usage.get('prompt_tokens')} "
        f"completion={usage.get('completion_tokens')} "
        f"tools={usage.get('tool_calls')} "
        f"elapsed_ms={usage.get('elapsed_ms')}",
        "",
    ]
(runs_root / "SIX_ANSWERS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(runs_root / "SIX_ANSWERS.md")
