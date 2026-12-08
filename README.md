# Book Friend / 私人书房

上传一本小说文本，agent 先读，再和你聊。

不是通用问答，也不是研究报告生成器。目标是一个有立场、能争论、会回原文的书友：

- 先给判断，再补具体场景；
- 事实、解释、价值分层；
- 用户说错时用原文顶住，用户说对时明确改；
- 每本书有自己的阅读档案，但档案只做导航，不是证据；
- 用户不编辑 prompt，agent 在对话里问、在后台自己调整策略。

## V2 快速开始

需要 Python 3.10+、Node 20+。

```bash
pip install -e ".[dev]"
cp .env.example .env        # 填 MIMO_API_KEY

# 生产模式：构建前端，Python 直接托管
cd web
npm install
npm run build
cd ..
PYTHONPATH=src python -m bookfriend serve --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。

可调预算（都有默认值，正常使用不需要改）：

```text
BOOKFRIEND_PROTOCOL=responses           # 或 chat_completions
BOOKFRIEND_PROTOCOL_FALLBACK=chat_completions
BOOKFRIEND_MAX_STEPS=80
BOOKFRIEND_MAX_TOOL_CALLS=60
BOOKFRIEND_TIME_BUDGET_S=900
BOOKFRIEND_CONTEXT_TOKENS=650000
BOOKFRIEND_OUTPUT_RESERVE_TOKENS=65536
BOOKFRIEND_COMPACT_AT_TOKENS=520000
BOOKFRIEND_KEEP_RECENT_TOKENS=120000
BOOKFRIEND_TOOL_RESULT_TOKENS=120000
BOOKFRIEND_COMPACTION_SUMMARY_TOKENS=12000
BOOKFRIEND_SEARCH_MAX_HITS=60
BOOKFRIEND_READ_MAX_LINES=1000
BOOKFRIEND_READ_MAX_CHARS=200000
```

上下文预算按 token，不按字符。聊天头部的“上下文”可以查看当前估算用量，并手动“压缩到现在”；压缩只改模型上下文，原始会话仍保留。

知识整理目前是手动 CLI，不随聊天自动运行：

```bash
PYTHONPATH=src python -m bookfriend.librarian --book <book_id>
PYTHONPATH=src python -m bookfriend.librarian --book <book_id> --dry-run
```

它读取 Journal 和原文，生成候选 Wiki / 阅读先验；只写 candidate，不自动 active。

阅读先验需要手动选择，只有优于“无先验 baseline”才会晋升：

```bash
PYTHONPATH=src python -m bookfriend.prior_selection --book <book_id>
```

回归评测：

```bash
PYTHONPATH=src python -m bookfriend.evaluation --book <book_id>
```

聊天头部的“知识”可以打开知识库面板：查看/启用 Wiki、候选先验、探针和报告，也可以手动触发整理、先验评估和回归。Wiki 是导航，不是证据；关键事实仍回原文。

开发模式：

```bash
# 终端 1：后端
PYTHONPATH=src python -m bookfriend serve --port 8000

# 终端 2：前端，Vite 代理 /api 到 8000
cd web
npm run dev
```

前端开发地址是 <http://127.0.0.1:5173>。

## 使用流程

1. 拖入 `.txt` / `.md`，填书名、作者（可选）；
2. 系统读取、检测编码、切章；上传完成后直接可用，不预生成全书档案；
3. 进入书房，问一个人、一段情节，或者一个你拿不准的地方；
4. agent 查目录、搜原文、读章节，必要时问你一个问题，或派研究子 Agent 查证据；
5. 回答流式出现，引文可点开原文；
6. 刷新/重启后，会话和阅读偏好都在。

## 数据

```text
data/library/<book_id>/
  book.json              # 元数据、状态
  raw/manifest.json      # 章节清单
  raw/001_....txt        # 原始章节
  profile.json           # 可选的阅读偏好；上传时不预生成
  memory/                # 章节卡；人物/场景卡可选
  sessions/<id>.jsonl    # 会话日志
  sessions/<id>.json     # 会话元数据
```

`data/library/` 与 `runs/` 不提交。模型 key 只从 `.env` 读，不写入仓库。

## 当前实现

- 主 Agent：工具循环、上下文压缩、流式输出、错误重试。
- 上传后只做切章和原文索引，不预生成人物/主题/全书小抄；
  回答靠目录、原文检索和阅读偏好。
- 稳定前缀缓存：固定规则 → 阅读偏好 → 历史；
  usage 记录 `cached_tokens` / `cache_miss_tokens`。
- 协议：默认 OpenAI Responses（无状态 `input` + `function_call_output`），
  流式 reasoning 和工具事件驱动过程面板；Chat Completions 只作应急回退：
  `BOOKFRIEND_PROTOCOL=chat_completions`。
- 过程面板：流式时默认展开，步骤追加，完成后折叠，刷新可恢复；
  停止/错误保持展开。reasoning 完整写入会话，但不会回灌模型上下文。
- 工具：目录、原文检索（多关键词/章内过滤）、读章、统计、book memory、联网。
- `ask_user`：关键不确定处暂停，前端内联问句；用户回答后继续。
- `update_reading_profile`：用户表达长期偏好或撤销旧规则时，agent 自己增删阅读档案；
  不需要用户改 prompt/JSON。
- `research`：只读原文的研究子 Agent，返回证据简报；主 Agent 不把简报当原文。
- 阅读档案：上传后由 agent 抽样阅读生成；偏好会写回档案，版本递增；
  短文本或模型空结果时用启发式补全人物/术语，只作导航。
- 证据护栏：0 工具引文重写、未核引文去引号、归属检查、可选 verifier。
- 会话：append-only JSONL，刷新恢复，支持多会话。
- 前端：React + Vite；纸色/墨色/少量朱砂；桌面与移动端；引用侧栏；停止/重试；
  首次运行缺 key 时给出明确提示。

## 边界

- 一次一本；不做多书混合、Java 控制面、计费、多租户。
- 先支持 `.txt` / `.md`；EPUB 未做。
- 模型会犯错；产品保证错误可见、可恢复，不保证永不犯错。
- 22 题 factbench 只保留为射雕 legacy 回归，不作为新书主评测。

## 测试

```bash
python -m pytest -q
cd web && npm run build
```

## 旧版记录

`novel_harness/` 是早期两阶段（web → local）+ 引用校验实验；
`bookfriend/dialogue.py`、`challenges.py`、`webtest.py`、`factbench.py` 是射雕专项回归，
不在新书启动路径。历史阶段报告在 `docs/STAGE_*.md`。
