from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .runner import RUNS_ROOT, _new_agent, _result_dict
from .session import SessionStore

FACT_CASES: list[dict[str, Any]] = [
    {
        "id": "five-monsters",
        "topic": "命案",
        "question": "江南五怪是谁杀的？",
        "required": [["欧阳锋"], ["杨康"], ["铁枪庙"]],
    },
    {
        "id": "guo-xiangyang",
        "topic": "章节/情节",
        "question": "郭靖在《射雕》里守过襄阳吗？",
        "required": [["襄阳"], ["第40章", "四十章", "第40回", "四十回"]],
    },
    {
        "id": "huang-legs",
        "topic": "人物/因果",
        "question": "黄药师为什么打断弟子们的腿？",
        "required": [
            ["陈玄风", "梅超风"],
            ["迁怒", "怒"],
            ["挑断", "打断", "震断"],
            ["无辜"],
        ],
    },
    {
        "id": "zhou-prison",
        "topic": "人物/因果",
        "question": "周伯通为什么被黄药师关在桃花岛？",
        "required": [
            ["九阴真经", "真经"],
            ["黄夫人", "冯衡", "冯蘅"],
            ["十五年", "一十五年"],
        ],
    },
    {
        "id": "yideng-child",
        "topic": "人物/因果",
        "question": "一灯大师为什么没有救瑛姑的孩子？",
        "required": [
            ["一灯", "段皇爷"],
            [
                "没救",
                "不救",
                "见死不救",
                "犹豫",
                "不肯救",
                "收回手",
                "没能力救",
                "能救",
            ],
        ],
        "optional": [["裘千仞"]],
    },
    {
        "id": "huangrong-first",
        "topic": "出场",
        "question": "黄蓉第一次出场是什么样子？",
        "required": [
            ["黄蓉"],
            ["小叫化", "乞丐", "叫化", "乞儿", "脏小孩", "贫儿"],
        ],
        "optional": [["张家口"]],
    },
    {
        "id": "guojing-18",
        "topic": "武功",
        "question": "郭靖的降龙十八掌是谁教的？",
        "required": [
            ["洪七公"],
            ["降龙十八掌", "十八掌", "十五掌", "亢龙有悔"],
        ],
    },
    {
        "id": "yang-kang-death",
        "topic": "结局",
        "question": "杨康是怎么死的？",
        "required": [
            ["杨康"],
            ["铁枪庙"],
            ["毒", "蛇"],
            ["软猬甲", "九阴白骨爪"],
        ],
    },
    {
        "id": "ouyang-feng-end",
        "topic": "结局",
        "question": "欧阳锋最后怎么样了？",
        "required": [["欧阳锋"], ["疯", "逆练", "九阴真经"], ["华山"]],
    },
    {
        "id": "feng-heng-death",
        "topic": "人物/因果",
        "question": "黄药师的妻子是怎么死的？",
        "required": [
            ["冯衡", "冯蘅", "黄夫人"],
            ["九阴真经", "默写"],
            ["死", "难产", "耗尽"],
        ],
    },
    {
        "id": "qiu-chuji-bet",
        "topic": "因果",
        "question": "江南七怪为什么去蒙古教郭靖？",
        "required": [
            ["丘处机"],
            ["赌", "约定"],
            ["郭靖"],
            ["十八年", "十八载"],
        ],
    },
    {
        "id": "tan-chuduan",
        "topic": "命案/因果",
        "question": "全真七子为什么找黄药师报仇？",
        "required": [
            ["谭处端"],
            ["欧阳锋"],
            ["嫁祸", "杀"],
            ["牛家村"],
        ],
    },
    {
        "id": "guojing-pact",
        "topic": "约定",
        "question": "郭靖答应欧阳锋饶他几次不死？",
        "required": [["三次"], ["黄蓉", "欧阳锋"]],
    },
    {
        "id": "mei-eyes",
        "topic": "因果",
        "question": "梅超风的眼睛是怎么瞎的？",
        "required": [
            ["梅超风"],
            ["柯镇恶"],
            ["毒菱", "暗器", "毒"],
        ],
    },
    {
        "id": "zhou-child",
        "topic": "命案",
        "question": "周伯通和瑛姑的孩子是谁打伤的？",
        "required": [["裘千仞"], ["孩子"]],
    },
    {
        "id": "huang-wife-name",
        "topic": "人物",
        "question": "黄药师的妻子叫什么名字？",
        "required": [["冯衡", "冯蘅", "阿衡", "冯氏"]],
    },
    {
        "id": "tan-killer",
        "topic": "命案",
        "question": "谭处端是谁杀的？死在哪里？",
        "required": [["欧阳锋"], ["牛家村"]],
    },
    {
        "id": "xiangyang-duration",
        "topic": "章节/情节",
        "question": "郭靖在《射雕》里守襄阳守了多久？",
        "required": [
            [
                "一夜",
                "一次",
                "临时",
                "短期",
                "很短",
                "一两天",
                "两天",
                "一场战役",
                "几天",
                "几日",
                "短短",
            ],
        ],
        "optional": [["第40章", "第40回", "四十章", "四十回"]],
    },
    {
        "id": "guojing-mother",
        "topic": "结局",
        "question": "郭靖的母亲是怎么死的？",
        "required": [
            ["李萍"],
            ["自尽", "自杀", "死"],
            ["成吉思汗", "锦囊", "蒙古"],
        ],
    },
    {
        "id": "ouyang-ke-death",
        "topic": "结局",
        "question": "欧阳克是怎么死的？",
        "required": [["欧阳克"], ["杨康"], ["杀", "刺", "死"]],
    },
    {
        "id": "shagu-parent",
        "topic": "人物",
        "question": "傻姑是谁的女儿？",
        "required": [["傻姑"], ["曲灵风"]],
    },
    {
        "id": "lu-chengfeng-exile",
        "topic": "因果",
        "question": "陆乘风为什么被逐出桃花岛？",
        "required": [
            ["陆乘风"],
            ["陈玄风", "梅超风"],
            ["偷", "盗", "迁怒"],
        ],
    },
]


def score_answer(answer: str, case: dict[str, Any]) -> dict[str, Any]:
    matched: list[str] = []
    missing: list[list[str]] = []
    for group in case["required"]:
        found = next((term for term in group if term in answer), None)
        if found is None:
            missing.append(list(group))
        else:
            matched.append(found)
    optional_matched: list[str] = []
    optional_missing: list[list[str]] = []
    for group in case.get("optional", []):
        found = next((term for term in group if term in answer), None)
        if found is None:
            optional_missing.append(list(group))
        else:
            optional_matched.append(found)
    return {
        "passed": not missing,
        "matched": matched,
        "missing": missing,
        "optional_matched": optional_matched,
        "optional_missing": optional_missing,
    }


def _write_answer(
    path: Path,
    case: dict[str, Any],
    result: Any,
    score: dict[str, Any],
) -> None:
    lines = [
        f"# {case['id']} · {case['topic']}",
        "",
        f"**问题**：{case['question']}",
        "",
        f"**结果**：{'PASS' if score['passed'] else 'FAIL'}",
        f"**命中**：{', '.join(score['matched']) or '-'}",
        f"**缺失**：{json.dumps(score['missing'], ensure_ascii=False)}",
        f"**可选缺失**：{json.dumps(score['optional_missing'], ensure_ascii=False)}",
        f"**耗时**：{result.elapsed_ms / 1000:.1f}s",
        f"**usage**：`{json.dumps(result.usage, ensure_ascii=False)}`",
        f"**工具**：{', '.join(item['tool'] for item in result.tool_trace) or '-'}",
        "",
        result.answer,
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def run_factbench(
    *,
    alias: str = "mimo-flash",
    max_tool_calls: int = 40,
    verify: bool = False,
    claim_check: bool = False,
    cases: list[dict[str, Any]] | None = None,
) -> Path:
    selected = cases or FACT_CASES
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = RUNS_ROOT / "factbench" / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    agent = _new_agent(alias)
    summary: dict[str, Any] = {
        "model": alias,
        "max_tool_calls": max_tool_calls,
        "verify": verify,
        "claim_check": claim_check,
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "cases": [],
    }

    for index, case in enumerate(selected, 1):
        print(f"[factbench] {case['id']}", flush=True)
        result = agent.run_question(
            case["question"],
            max_tool_calls=max_tool_calls,
            thinking="disabled",
            verify=verify,
            claim_check=claim_check,
        )
        score = score_answer(result.answer, case)
        task_dir = run_dir / f"{index:02d}-{case['id']}"
        task_dir.mkdir(parents=True, exist_ok=True)
        SessionStore(task_dir / "session.jsonl").append(result)
        payload = {
            "case": case,
            "score": score,
            "result": _result_dict(result),
        }
        (task_dir / "result.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        _write_answer(task_dir / "answer.md", case, result, score)
        summary["cases"].append(
            {
                "id": case["id"],
                "topic": case["topic"],
                "question": case["question"],
                "score": score,
                "elapsed_ms": result.elapsed_ms,
                "usage": result.usage,
                "tools": [item["tool"] for item in result.tool_trace],
            }
        )
        print(
            f"[done] {case['id']} "
            f"{'PASS' if score['passed'] else 'FAIL'} "
            f"{result.elapsed_ms / 1000:.1f}s "
            f"tools={result.usage['tool_calls']}",
            flush=True,
        )

    passed = sum(1 for item in summary["cases"] if item["score"]["passed"])
    summary["passed"] = passed
    summary["total"] = len(summary["cases"])
    summary["elapsed_ms"] = sum(
        item["elapsed_ms"] for item in summary["cases"]
    )
    summary["usage"] = {
        key: sum(item["usage"].get(key, 0) for item in summary["cases"])
        for key in (
            "prompt_tokens",
            "completion_tokens",
            "reasoning_tokens",
            "llm_calls",
            "tool_calls",
            "web_calls",
        )
    }
    summary["finished_at"] = datetime.now().isoformat(timespec="seconds")
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"[factbench] {passed}/{summary['total']} passed "
        f"{summary['elapsed_ms'] / 1000:.1f}s",
        flush=True,
    )
    return run_dir
