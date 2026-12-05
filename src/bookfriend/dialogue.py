from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .agent import QuestionResult
from .runner import RUNS_ROOT, _new_agent, _result_dict
from .session import SessionStore

DIALOGUES: list[dict[str, Any]] = [
    {
        "id": "huang-yaoshi",
        "topic": "黄药师",
        "turns": [
            "评价一下黄药师。",
            "我觉得他就是个自私的暴君，对弟子那么狠，根本不配当师父。你别和稀泥。",
            "可他后来创旋风扫叶腿、暗中照拂弟子，这不说明他还是在乎吗？",
        ],
    },
    {
        "id": "zhou-botong",
        "topic": "周伯通",
        "turns": [
            "周伯通这个人怎么样？",
            "我觉得他毫无担当：跟瑛姑的事一走了之，段王爷对他那么好，他给人家戴绿帽子。",
            "但他守了九阴真经十五年，也算是尽责吧？",
        ],
    },
    {
        "id": "guo-jing",
        "topic": "郭靖",
        "turns": [
            "郭靖真的是傻小子吗？",
            "他明明就是笨，学东西那么慢，江南七怪都教不会，这还不叫傻？",
            "可他最后守襄阳、跟成吉思汗论英雄，这不叫大智若愚吗？",
        ],
    },
]


def _state(topic: str, turn: int, user_text: str, previous: QuestionResult | None) -> dict[str, Any]:
    return {
        "topic": topic,
        "turn": turn,
        "user_position": user_text,
        "ai_last_stance": (previous.answer[:1500] if previous else ""),
        "last_tools": (
            [item.get("tool") for item in previous.tool_trace][-8:]
            if previous
            else []
        ),
        "goal": f"和用户聊透《射雕》里的{topic}，形成有依据、有立场的判断，不强行说服。",
        "todos": (
            [
                "先给一个明确判断",
                "具体场景回原文核对",
                "留一个能继续的钩子",
            ]
            if turn == 1
            else [
                "接住用户的新证据",
                "判断哪一层成立、哪一层不成立",
                "只改该改的地方",
                "给下一步",
            ]
        ),
        "turn_rule": (
            "第一轮：最多 3 段，一个判断 + 一个场景 + 一个钩子；工具最多 4 次。"
            if turn == 1
            else "追问：每轮只推进一个点；先接住用户的新证据，再决定改不改。"
        ),
        "note": "保持立场；只在证据或论证真的改变时修改。",
    }


def _write_turn(path: Path, turn: int, result: QuestionResult) -> None:
    path.write_text(
        "\n".join(
            [
                f"# Turn {turn}",
                "",
                f"**问题**：{result.question}",
                "",
                f"**状态**：{result.status}",
                f"**耗时**：{result.elapsed_ms / 1000:.1f}s",
                f"**usage**：`{json.dumps(result.usage, ensure_ascii=False)}`",
                f"**工具**：{', '.join(item['tool'] for item in result.tool_trace) or '-'}",
                "",
                result.answer,
                "",
            ]
        ),
        encoding="utf-8",
    )


def run_dialogue(
    dialogue: dict[str, Any],
    *,
    run_dir: Path,
    alias: str = "mimo-flash",
) -> dict[str, Any]:
    topic = dialogue["topic"]
    turns = dialogue["turns"]
    task_dir = run_dir / dialogue["id"]
    task_dir.mkdir(parents=True, exist_ok=True)
    agent = _new_agent(alias)
    session = SessionStore(task_dir / "session.jsonl")
    history: list[dict[str, Any]] = []
    previous: QuestionResult | None = None
    records: list[dict[str, Any]] = []

    for index, user_text in enumerate(turns, 1):
        print(f"[dialogue] {dialogue['id']} turn {index}", flush=True)
        turn_state = _state(topic, index, user_text, previous)
        result = agent.run_question(
            user_text,
            history=history,
            state=turn_state,
            max_tool_calls=8 if index == 1 else 12,
            thinking="disabled",
            verify=False,
        )
        (task_dir / f"turn{index}.json").write_text(
            json.dumps(_result_dict(result), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        session.append(result, state=turn_state)
        _write_turn(task_dir / f"turn{index}.md", index, result)
        records.append(
            {
                "turn": index,
                "user": user_text,
                "result": _result_dict(result),
            }
        )
        history = result.history
        previous = result
        print(
            f"[done] {dialogue['id']} turn {index} "
            f"{result.elapsed_ms/1000:.1f}s "
            f"tools={result.usage['tool_calls']}",
            flush=True,
        )

    lines = [f"# {topic}", ""]
    for record in records:
        result = record["result"]
        lines += [
            f"## Turn {record['turn']}",
            "",
            f"**用户**：{record['user']}",
            "",
            result["answer"],
            "",
            f"- 耗时：{result['elapsed_ms'] / 1000:.1f}s",
            f"- usage：`{json.dumps(result['usage'], ensure_ascii=False)}`",
            f"- 工具：{', '.join(item['tool'] for item in result['tool_trace']) or '-'}",
            "",
        ]
    (task_dir / "dialogue.md").write_text("\n".join(lines), encoding="utf-8")
    payload = {"id": dialogue["id"], "topic": topic, "turns": records}
    (task_dir / "dialogue.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


def run_all_dialogues(alias: str = "mimo-flash") -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = RUNS_ROOT / "dialogues" / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "model": alias,
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "dialogues": [],
    }
    for dialogue in DIALOGUES:
        summary["dialogues"].append(
            run_dialogue(dialogue, run_dir=run_dir, alias=alias)
        )
    summary["finished_at"] = datetime.now().isoformat(timespec="seconds")
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return run_dir
