# novels-harness

面向长文本（《射雕英雄传》）的 **agent harness** 实验。目标不是做通用框架，而是验证：

- 一个主 Agent，够用的工具，能不能像书友一样聊；
- 模型自己决定查不查、查多深，而不是走固定流水线；
- 质量优先，同时记录耗时和 token。

## 两个入口

- **`bookfriend`**：当前主实验。单 Agent + 5 个工具 + 书友 prompt，不做强制
  联网/引用/`finish` 表单。
- **`novel_harness`**：早期两阶段（web → local）+ 引用校验实验，保留用于对照。

## 快速开始

```bash
cp .env.example .env
# 填 MIMO_API_KEY；把 NOVEL_DATA_ROOT 指向你的语料目录
# 语料格式：<book>/raw/manifest.json + 章节 txt（由 novel-splitter 生成）

PYTHONPATH=src python -m bookfriend tasks
PYTHONPATH=src python -m bookfriend smoke --question "黄蓉第一次出场时的形象"
PYTHONPATH=src python -m bookfriend run --model mimo-flash
PYTHONPATH=src python -m bookfriend dialogues --model mimo-flash
PYTHONPATH=src python -m bookfriend dialogue --id huang-yaoshi
PYTHONPATH=src python -m bookfriend challenges --model mimo-flash
PYTHONPATH=src python -m bookfriend challenge --id ai-right --verify
PYTHONPATH=src python -m bookfriend webtests --model mimo-flash
PYTHONPATH=src python -m bookfriend chat
PYTHONPATH=src python -m bookfriend chat --session runs/bookfriend/chat/xxx.jsonl
PYTHONPATH=src python -m bookfriend chat --claim-check
PYTHONPATH=src python -m bookfriend challenges --model mimo-flash --claim-check
PYTHONPATH=src python -m bookfriend factbench --model mimo-flash
```

书友实验的输出在 `runs/bookfriend/<timestamp>/`；完整报告在
`docs/EXPERIMENT_REPORT.md`。`runs/` 不提交。

早期 harness：

```bash
PYTHONPATH=src python -m novel_harness models
PYTHONPATH=src python -m novel_harness smoke --model mimo-flash
PYTHONPATH=src python -m novel_harness run --models mimo-flash --runs 1
PYTHONPATH=src python -m novel_harness report
```

## 目录

```text
src/
├── bookfriend/       # 单 Agent、五工具、书友式回答
└── novel_harness/    # 早期两阶段 + 引用校验实验
docs/                 # 契约、实验协议、实验报告
tests/                # 本地测试，不调用模型
```

## 关键设计

- 模型是策略，harness 是环境；harness 不预选证据。
- 工具：章节列表、全文检索、读章节、统计、book memory、联网。
- `search_text` 支持多关键词空格分隔和 `chapter` 章内过滤；多词命中行优先。
- `book_memory`：章节一句话、人物别名/首次出场、关键场景，只做导航。
- `factbench`：22 道固定事实题，覆盖命案/因果/结局/出场/章节归属；
  输出每题 answer.md 和汇总通过率，支持 `--case` 单题重跑。
- 默认让模型自己判断：书内事实回原文，外部信息才联网。
- 旧工具观察会压缩，避免上下文无限增长。
- 每题有 append-only `session.jsonl`，记录 turn、goal/todos、trace；
  可从日志重建最近对话和状态。
- 上下文超过 96k 字符时触发 compaction：`thinking=disabled` 的模型摘要 +
  最近 12 条消息；失败时规则压缩兜底。
- 同一轮泛搜 2 次后会提示必须 `read_chapter`；`book_memory` 支持自然语言场景查询。
- `chat` 入口支持连续对话；退出后用同一个 `session.jsonl` 恢复 history/state。
- 证据护栏：
  - 0 工具但出现引文/章节，会触发一次 `source_retry`；
  - 引文未在本地原文找到，会触发一次 `quote_retry`，仍找不到则去掉引号并标“待核”；
  - 反驳开场自动去掉“你说得对 / 我上一轮说得不够”。
- 对话追问工具预算 8 次；复杂题优先收口，不重复读章。
- 每次问答记录耗时、prompt/completion tokens、工具调用、联网次数；
  每题有 `trace.json` 和 answer.md 时间线。
- 多轮对话注入最小“对话账本”，用于保持立场和记录用户观点；
  反驳时不使用“你说得对”开场，输出做长段落去重。
- `challenges`：四类分歧压力测试（用户对/AI 错、AI 对/用户错、
  两边部分对、原文模糊）。
- `--claim-check` 可选做轻量归属检查：抽 2 条“第X章 + 谁做了什么”，
  本地检索片段后调用一次模型判断；只给 contradicted 追加校正，默认关闭。
- `--verify` 可选开启完整事实校对：只改 contradicted，unverified 只进 issues，
  不给整篇加“待核”；默认关闭，避免额外延迟。
- 书友回答不强制引用；需要出处时再查。

## 环境

- Python 3.10+
- 无第三方依赖；只用标准库
- 模型：MiMo `mimo-v2.6-flash`（默认）；DeepSeek `deepseek-flash` 可选
- 语料不随仓库提交；请自行放置 `data/novels/` 或配置 `NOVEL_DATA_ROOT`

## 测试

```bash
python -m pytest -q
```
