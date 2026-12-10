# Book Friend / 私人书房

上传一本小说文本，agent 先读，再和你聊。

目标不是通用问答，也不是研究报告生成器，而是一个**有立场、能争论、会回原文**的书友：

- 先给判断，再补具体场景；
- 事实、解释、价值分层；
- 用户说错时用原文顶住，用户说对时明确改；
- 每本书有自己的阅读档案，但档案只做导航，不是证据；
- 用户不编辑 prompt，agent 在对话里问、在后台自己调整策略。

产品原则：**质量优先，其次性能和成本。**

产品定位是**读完之后的书友聊天**，不是阅读前的无剧透导读：默认允许讨论结局、凶手、反转和人物死亡，阅读地图也会正常写这些内容。只有读者自己明确说“不要剧透”时，才作为个人偏好处理。

## 快速开始

需要 Python 3.10+、Node 20+。

```bash
pip install -e ".[dev]"
cp .env.example .env        # 填模型 API key

cd web-next
npm install
npm run build
cd ..

# 可选：旧 lab 界面（/legacy/?lab=1）
cd web
npm install
$env:VITE_BASE='/legacy/'; npm run build   # PowerShell
# VITE_BASE=/legacy/ npm run build         # bash
cd ..

bookfriend --host 127.0.0.1 --port 8000
# 或：PYTHONPATH=src python -m bookfriend --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。

开发模式：

```bash
# 终端 1：后端
bookfriend --port 8000

# 终端 2：新前端，Vite 代理 /api 到 8000
cd web-next
npm run dev
```

前端开发地址是 <http://127.0.0.1:5174>。旧 lab 界面仍可用 `cd web && npm run dev`（5173）。

## 可调预算

都有默认值，正常使用不需要改：

```text
BOOKFRIEND_PROTOCOL=responses           # 或 chat_completions
BOOKFRIEND_PROTOCOL_FALLBACK=chat_completions
BOOKFRIEND_FALLBACK_MODEL=              # 例如 deepseek-flash；空则不跨模型 fallback
BOOKFRIEND_CIRCUIT_FAILURES=3           # 连续失败多少次后熔断主模型
BOOKFRIEND_CIRCUIT_COOLDOWN_S=60        # 熔断冷却时间
BOOKFRIEND_MAX_STEPS=12
BOOKFRIEND_MAX_TOOL_CALLS=12
BOOKFRIEND_TIME_BUDGET_S=180
BOOKFRIEND_FINAL_GRACE_S=30  # 预算用尽后强制收尾的额外时间
BOOKFRIEND_QUOTE_TIME_BUDGET_S=90  # 点名要原文的 fast path 超时后直接收尾
BOOKFRIEND_TURN_RUNTIMES=128  # 已完成 turn 的内存事件日志保留条数
BOOKFRIEND_TURN_SNAPSHOT_INTERVAL_S=0.75  # 进行中轮次写入可恢复草稿的间隔
BOOKFRIEND_MAX_OUTPUT_TOKENS=4096
BOOKFRIEND_TOOL_STEP_TIMEOUT_S=45       # 工具阶段连续思考超时会要求直接查/答；0 关闭
BOOKFRIEND_ENABLE_RESEARCH=off          # 研究子 Agent 默认关闭；on 才开放
BOOKFRIEND_CONTEXT_TOKENS=650000
BOOKFRIEND_OUTPUT_RESERVE_TOKENS=65536
BOOKFRIEND_COMPACT_AT_TOKENS=520000
BOOKFRIEND_KEEP_RECENT_TOKENS=120000
BOOKFRIEND_TOOL_RESULT_TOKENS=120000
BOOKFRIEND_COMPACTION_SUMMARY_TOKENS=2000
BOOKFRIEND_SEARCH_MAX_HITS=24
BOOKFRIEND_SEARCH_HIT_CAP=200
BOOKFRIEND_READ_MAX_LINES=1000
BOOKFRIEND_READ_MAX_CHARS=60000
BOOKFRIEND_AUTO_PROFILE=on              # 上传后后台生成阅读档案；off 可省额度
BOOKFRIEND_PROFILE_SAMPLE_CHARS=40000
BOOKFRIEND_PROFILE_LINES_PER_CHAPTER=60
BOOKFRIEND_PROFILE_MAX_CHAPTERS=24
BOOKFRIEND_USE_PRIOR=off                 # 阅读先验选择是实验，默认不注入新会话
BOOKFRIEND_CLAIM_CHECK=off               # on 时对事实句做归属校对；每个 claim 一次判定调用，会增加延迟
```

上下文预算按 token，不按字符。聊天头部的“上下文”可以查看当前估算用量，并手动“压缩到现在”；压缩只改模型上下文，原始会话仍保留。

## 使用流程

1. 拖入 `.txt` / `.md`，填书名、作者（可选）；
2. 系统读取、检测编码、切章；上传完成后直接可用；
3. 进入书房，问一个人、一段情节，或者一个你拿不准的地方；
4. agent 查目录、搜原文、读章节，必要时问你一个问题；研究子 Agent 默认关闭，可用 `BOOKFRIEND_ENABLE_RESEARCH=on` 开启；
5. 回答流式出现；读者模式只显示可回到原文的引用，lab 模式保留“查过”记录；
6. 刷新/重启后，会话和阅读偏好都在。

## 数据

```text
data/library/<book_id>/
  book.json              # 元数据、状态、语料指纹
  raw/manifest.json      # 章节清单
  raw/001_....txt        # 原始章节
  profile.json           # 书的自动阅读档案（题材/风格/人物/术语）
  readers/<id>.json      # 读者偏好、边界、进度、未解决问题（默认 local）
  book_map.db            # SQLite 阅读地图：章节/人物/场景（按需构建）
  memory/chapter_map.json # 章节导航卡（人物/场景 JSON 是 book_map 的源数据）
  sessions/<id>.jsonl    # 会话日志（完整对话，可恢复）
  sessions/<id>.json     # 会话元数据
  knowledge/
    journal.jsonl        # 轮次级证据流水账
    wiki.jsonl           # 候选/生效 Wiki
    priors.jsonl         # 候选/生效阅读先验
    probes.jsonl         # 评测探针
    active_prior.json    # 当前先验指针
    knowledge.db         # SQLite 只读模型（从 JSONL 重建）
    librarian.json       # 整理游标和运行历史
    prior_selection.json # 最近一次先验选择报告
    eval_report.json     # 最近一次回归评测报告
```

`data/library/` 与 `runs/` 不提交。模型 key 只从 `.env` 读，不写入仓库。

## 证据与知识

- **原文是唯一证据**：章节、行号、原句由工具返回；Wiki / 档案 / 先验只做导航。
- **引用有来源**：`read_chapter` / `search_text` 的 span 会记录为 `observed`；回答里真正引用的句子标记为 `quoted`。
- **引文核对**：回答中的引文会先对照本轮读过的 span，再对照全书；全书存在但本轮没读过的，保留为“回忆引用”，不会被误删。
- **Journal**：每轮记录问题、回答摘要、工具、引用坐标、语料指纹；Librarian 从 Journal + 原文提炼候选 Wiki / 先验。
- **知识沉淀 + 回归评测**：Librarian 只写 candidate；人工在知识库面板启用。阅读先验选择是实验功能，比较 baseline / active / candidates，并通过 holdout 和成本约束；默认 `BOOKFRIEND_USE_PRIOR=off`，不注入新会话。回归评测带 probe set hash，集合变了就不做跨版本否决。
- **阅读地图**：知识库里的“建阅读地图”会把章节、人物、场景整理成 `book_map.db`（SQLite）；它只作导航，不是证据。

知识整理也可以无头运行（server 停止时更安全）：

```bash
PYTHONPATH=src python -m bookfriend.librarian --book <book_id>
PYTHONPATH=src python -m bookfriend.librarian --book <book_id> --dry-run
PYTHONPATH=src python -m bookfriend.prior_selection --book <book_id>
PYTHONPATH=src python -m bookfriend.evaluation --book <book_id>
```

## 当前实现

- 主 Agent：工具循环、上下文压缩、流式输出、错误重试。
- 上传后切章和建原文索引；书的阅读档案后台生成，失败不影响聊天。
- 读者偏好单独存在 `readers/<id>.json`，和书的自动档案分开。
- 阅读地图按需构建到 `book_map.db`，Agent 的 `book_memory` 优先查 SQLite 地图。
- 稳定前缀缓存：固定规则 → 阅读偏好 → 历史；usage 记录 `cached_tokens` / `cache_miss_tokens`。
- 协议：默认 OpenAI Responses（无状态 `input` + `function_call_output`），流式 reasoning 和工具事件驱动过程面板；Chat Completions 只作应急回退。
- 读者模式过程：流式时只显示一行状态（在翻书/在读第 X 章）；不在工具调用前后生成“边查边说”旁白。lab 模式（`?lab=1`）保留完整步骤和 reasoning。
- 工具：目录、原文检索（多关键词/章内过滤/连续短语优先）、读章、统计、章节卡、Wiki、联网、提问、阅读档案更新；研究子 Agent 默认关闭，需 `BOOKFRIEND_ENABLE_RESEARCH=on`。
- 子 Agent：当前 `research` 仍是一次性同步调用，没有独立 Session/生命周期；完整差距与目标是 `docs/DSH_SUBAGENT_GAP_REPORT.md`。
- Harness 对齐调研：`docs/dsh-wiki/README.md`，按 DSH 源码逐条证据整理；子 Agent 报告是其中的专题附录。
- 证据护栏：读者只显示本轮可定位的 `quoted` 引用；有查过记录但没有可定位引文时显示“本轮未引用原句”，无原文观察时显示“本轮未查原文”；0 工具引文重写、未核引文去引号并就地标注、归属检查。`ClaimChecker` 可通过 `BOOKFRIEND_CLAIM_CHECK=on` 接入（默认关闭，逐 claim 判定会增加延迟）；`AnswerVerifier` 仍只用于离线/评测。
- 会话：append-only JSONL，刷新恢复，支持多会话、停止/重试、手动压缩；reader 隐藏零消息和仅取消的会话。进行中的 turn 会先写 `turn_start`，并按间隔写 `turn_snapshot`；刷新后可渲染原问题和正文草稿，并从 `Last-Event-ID` 续流。服务重启时未完成的 turn 会收尾为 `interrupted`，保留问题与草稿并给出重试，不静默丢失。
- 前端：React 19 + Vite + TypeScript，`web-next/` 是新的 reader 界面，由后端挂在 `/`；阅读列 720px，纸色/墨色/少量朱砂，会话按日期分组并可搜索、删除，引用抽屉显示精确引文块和上下文，移动端为抽屉导航。旧界面保留在 `/legacy/?lab=1`，用于 lab/知识库/完整过程面板。Playwright 冒烟覆盖书架、会话、进行中回合恢复、引用抽屉、390/768/1440、长回答、reduced motion、提问卡、停止/继续、错误重试和上传对话框。

## 开发守则

编码偏好、反屎山规则、Python 设计模式取舍见 `docs/CODING_PREFERENCES.md`。
AI 链路可靠性（turn 幂等、SSE 续传、deadline、取消）见
`docs/AI_RELIABILITY_ITERATIONS.md`；进行中 turn 的持久化与刷新恢复见
`docs/TURN_STATE_PERSISTENCE.md`；前端重写方向见
`docs/FRONTEND_REWRITE_BRIEF.md`。

产品验收以真实浏览器连续对话 + 后端 Journal/usage/trace 证据为准；pytest 不是验收门槛。
读者模式的主回归问题固定为“你觉得对郭靖影响最大的是谁”，测试标准见
`docs/CANONICAL_READER_TEST.md`。

## 边界

- 当前是单书/单部署的产品形态，不做多租户、计费、Java 控制面。
- 同一本书可原地替换正文（`POST /api/books/{id}/replace`）：Session 和读者偏好保留，旧 Wiki/先验归档，旧 Journal 因语料指纹变化不再被整理。
- 先支持 `.txt` / `.md`；EPUB 未做。
- 模型会犯错；产品保证错误可见、可恢复，不保证永不犯错。
- `novel_harness` 只保留 `book.py` / `config.py` / `llm.py` 作为底层语料和模型适配；旧的两阶段实验 harness 与射雕专项 CLI 已移除。
- 评测探针目前由人工维护；没有用户反馈自动生成 probe。

## 验收

产品验收以真实浏览器连续对话 + 后端 Journal/usage/trace 证据为准。现有
pytest 只作回归参考，不是验收门槛；前端改动用
`cd web-next && npm run lint && npm test && npm run build && npm run test:e2e`
检查类型、测试、构建和真实浏览器冒烟。
