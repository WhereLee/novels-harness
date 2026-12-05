from __future__ import annotations

import json
from pathlib import Path

ROOT = Path("runs/bookfriend")
MAIN = ROOT / "20261205-231457"
SMOKE = ROOT / "smoke" / "smoke" / "result.json"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


pair = load(MAIN / "pair" / "result.json")
single1 = load(SMOKE)
single2 = load(MAIN / "single2" / "result.json")
single3 = load(MAIN / "single3" / "result.json")
single4 = load(MAIN / "single4" / "result.json")

rows = [
    ("Q1 武功/武学", pair["q1"]),
    ("Q2 推荐角色", pair["q2"]),
    ("黄蓉第一次出场", single1),
    ("评价黄药师", single2),
    ("郭靖与欧阳锋的约定", single3),
    ("郭靖真的是傻小子吗", single4),
]

lines = [
    "# Book Friend Harness 试跑报告",
    "",
    "模型：`mimo-v2.6-flash`。一个主 Agent、五个工具（章节/检索/阅读/统计/联网），",
    "没有 L0–L3 路由、没有子 Agent、没有强制 finish 表单。联网工具可用，但本轮六题都没有调用。",
    "",
    "## 总览",
    "",
    "| 题目 | 耗时 | prompt | completion | 工具 | 联网 |",
    "| --- | ---: | ---: | ---: | ---: | ---: |",
]
for name, result in rows:
    usage = result["usage"]
    lines.append(
        f"| {name} | {result['elapsed_ms'] / 1000:.1f}s | "
        f"{usage['prompt_tokens']} | {usage['completion_tokens']} | "
        f"{usage['tool_calls']} | {usage['web_calls']} |"
    )
total_time = sum(result["elapsed_ms"] for _, result in rows) / 1000
total_prompt = sum(result["usage"]["prompt_tokens"] for _, result in rows)
total_completion = sum(result["usage"]["completion_tokens"] for _, result in rows)
lines += [
    "",
    f"合计：约 **{total_time/60:.1f} 分钟**，"
    f"**{total_prompt:,} prompt + {total_completion:,} completion tokens**。",
    "",
    "> 注：黄蓉第一次出场第一次运行触发了 MiMo 的内容过滤，"
    "加入“只写服饰、神态、语言、气质，不写身体/亲密细节”的安全重试后，"
    "第二次 65.7s 成功。下面贴的是成功版本。",
    "",
    "## 回答",
    "",
]
for name, result in rows:
    usage = result["usage"]
    lines += [
        f"### {name}",
        "",
        f"**问题**：{result['question']}",
        "",
        f"**耗时**：{result['elapsed_ms'] / 1000:.1f}s  "
        f"**usage**：`{json.dumps(usage, ensure_ascii=False)}`",
        "",
        result["answer"],
        "",
    ]

lines += [
    "## 我的评估",
    "",
    "### 质量",
    "",
    "- 这版明显更像书友：有判断、有具体场景、有情绪，不再是一份“研究简报”。",
    "- 最好的三题：黄蓉第一次出场、评价黄药师、郭靖是不是傻小子。都有明确立场，"
    "不是干巴巴的人物介绍。",
    "- 郭靖与欧阳锋的约定这题，模型自己把三条“饶命”串了起来，说明工具和上下文够用；"
    "但 223s、16 次工具，偏慢。",
    "- 六题都没有联网，说明“书内事实用本地原文”这个判断是成立的；联网工具保留即可，不必默认打开。",
    "",
    "### 成本/延迟",
    "",
    "- 简单事实（黄蓉出场）23s / 18k prompt；加入安全重试后 66s / 40k。",
    "- 复杂题（黄药师、郭靖约定、郭靖傻不傻）110–223s / 139k–161k prompt。",
    "- 主要成本不是模型输出，而是工具结果反复进入上下文；单题 15–16 次工具是上限边缘。",
    "",
    "### 问题",
    "",
    "1. 复杂题仍然会“查很多、读很多”，需要更轻的 book memory 或更强的检索计划。",
    "2. 单题工具上限 15 次，郭靖约定/郭靖傻不傻都碰到了上限；答案质量没崩，"
    "但说明还可以更早收口。",
    "3. 没有做 claim-level 校验；这版靠模型自觉，书友感优先，暂不强制引用。",
    "4. 内容过滤会误伤正常文学问题；需要保留安全重试，但不要把它变成固定报告模板。",
    "",
    "## 下一步",
    "",
    "- 保留这套最小 harness：一个主 Agent + 五个工具 + 书友 prompt。",
    "- 加一个轻量 book memory（人物别名、章节一句话、关键场景），先降低复杂题的检索次数。",
    "- 复杂题先 `stats` 看分布，再集中读 3–5 章；不要 15 次散查。",
    "- 再和开源的 DSH 做对照分析，而不是现在加路由/子 Agent。",
]
(ROOT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(ROOT / "REPORT.md")
