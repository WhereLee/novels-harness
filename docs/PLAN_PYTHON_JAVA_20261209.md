# Python + Java 双栈计划与修复清单

> 状态：历史归档（2026-12-09）。现行契约以冻结架构 C0–C5 为准：浏览器传输已改为 WS mux（SSE 不再是基线，见 ARCHITECTURE_foundation §C4）；HMAC canonical 已改为 `METHOD\nTARGET\nTIMESTAMP\nNONCE\nSHA256(body)`，`TARGET = path + 原始 query`（`src/bookfriend/internal_auth.py:30-42`）。文中计数为写作时点快照。

- 日期：2026-12-09
- 依据：仅代码审计结论（`src/` 30 模块、`web/` 9 源文件、`tests/` 26 文件、`scripts/` 3 文件），未采信任何既有文档或注释
- 行号说明：本文所有 `file:line` 指向**改动前**的基线（commit `afbd9d4`），改动后行号会漂移；请以符号名为准
- 范围：Python 侧全部可做项本次执行；需要 Java 编码的项搁置

---

## 1. 目标与范围

### 目标

把当前"本地单用户可用"的项目，补齐到**可交付给 Java 侧接手企业基建**的状态：Python 保留 AI 链路并修完内部缺陷，跨语言契约先冻结，Java 侧按契约新建鉴权、持久化、额度、审计。

### 明确不做（本次）

| 不做 | 原因 |
|---|---|
| Java 侧任何代码 | 用户指令：需要 Java 编码的暂且搁置 |
| 状态外置（Redis / 数据库） | 依赖 Java 侧选型，决策未拍板 |
| 跨进程取消（D2） | 依赖外部状态存储 |
| Java↔Python 的 wire-level 契约测试（D5） | 需要 Java client 才能写 |
| 改变 CLI 基准使用的数据源（B8 语义部分） | 会改变基准测量的对象，属产品决策 |

### 边界原则

**harness 留在 Python。** agent 循环、提示词、工具 schema、答案闸门、压缩、评测打分是与模型行为耦合、需要快速迭代的部分；鉴权、事务、审计是稳定且需要企业标准的部分。这条边界与现有 `bookfriend` / `novel_harness` 的包划分一致，不新增概念。

---

## 2. 分工边界

| 层 | 归属 | 内容 |
|---|---|---|
| AI 链路 | **Python（保留）** | agent 循环、协议客户端、原文检索与切章、四道答案闸门、上下文压缩、知识飞轮（librarian / prior_selection / evaluation）、评测基准 |
| 企业基建 | **Java（新建，搁置）** | 认证授权、用户与书库归属、会话持久化、上传网关、额度计费、审计、结构化日志汇聚 |
| 契约 | **两边共守** | 见第 3 节 |

---

## 3. 跨语言契约（先冻结，Java 侧按此实现）

### 3.1 语料与引用坐标

- 真相源：`<book_root>/raw/manifest.json` + `NNN_<title>.txt`
- `manifest.json` 结构：`{book, author, source, encoding, created_at, sections: [{seq, kind, title, file, chars}]}`
- 行切分规则：Python `str.splitlines()`，**章内行号 1-based**
- 引用坐标：`(book_id, chapter_seq, line)`。`seq` 来自切章时的位置编号，**不是稳定 ID**
- **约束：语料只由 Python 解释。** Java 只存取文件，不解析、不重新切章、不自行编号

### 3.2 SSE 事件协议

| 事件 | 载荷 |
|---|---|
| `status` | `{message, event, tool}` |
| `delta` | `{text}` |
| `reasoning` | `{text}` |
| `process` | `{step}` |
| `heartbeat` | `{elapsed_ms}` |
| `done` | `{answer, status, elapsed_ms, usage, ask, citations, process, reasoning, timings, protocol, profile_version, fallback_reason}` |
| `cancelled` | `{process, reasoning, usage}` |
| `error` | `{message, detail, process, reasoning, usage, request_id}` |

- 分隔符：`event: <name>\ndata: <json>\n\n`
- 心跳：空闲 2 秒发一次 `heartbeat`，**Java 代理必须原样透传，不得缓冲、不得聚合**
- 响应头：`Cache-Control: no-cache`、`X-Accel-Buffering: no`

### 3.3 错误体

现状是 `HTTPException(status_code, detail=<中文>)`，前端读 `data.detail`。
**建议冻结为** `{code, message, detail, request_id}`，Java 侧统一错误码；`detail` 保留为人类可读串。**本次未改**（改前端解析属契约变更，需与 Java 侧同时落地）。

### 3.4 usage 上报

- 口径：`prompt_tokens / completion_tokens / reasoning_tokens / cached_tokens / cache_miss_tokens / llm_calls / tool_calls / web_calls`
- 时机：**成功、取消、失败三条路径都必须上报**（本次已补齐后两条）

### 3.5 服务间鉴权（Python 侧已实现，Java 侧待实现）

- 请求头：`X-Bookfriend-Timestamp`（unix 秒）、`X-Bookfriend-Nonce`（≥16 字符随机串）、`X-Bookfriend-Signature`
- canonical string（`\n` 连接，顺序固定）：
  `METHOD\nTARGET\nTIMESTAMP\nNONCE\nSHA256(body)`（2026-12-09 原文为 `PATH`；现行实现与冻结架构为 `TARGET = path + 原始 query`，以代码为准）
- 签名：`HMAC-SHA256(secret, canonical)`，hex 小写
- 校验：时间窗 ±300 秒；nonce 在窗口内不可复用（进程内去重）
- 开关：环境变量 `BOOKFRIEND_INTERNAL_AUTH_SECRET`。**未设置时行为不变**（本地开发直通）；设置后所有 `/api/*` 强制验签
- **Java 侧必须严格按上述 canonical string 实现**，且每个 Java client 都要有 wire-level 契约测试

### 3.6 知识库 schema

- `wiki.jsonl`：状态机 `candidate → active` / `candidate|active → disputed` / `candidate|active|disputed → archived`
- `priors.jsonl`：状态机 `candidate → active`（同 book 内其他 active 转 `superseded`）/ `→ archived`
- `probes.jsonl`：`active ↔ retired`，`kind ∈ {real, failure, genre_trap, holdout}`
- `journal.jsonl`：追加式，id 形如 `<session_id>:<turn>`，按 id 去重

---

## 4. 修复清单

### A 类：Python 内部，与 Java 无关 —— **本次全部执行**

| # | 问题 | 改法 | 状态 |
|---|---|---|---|
| A1 | `ResponsesClient._payload` 不含 `temperature`，默认协议下配置静默失效 | 补进 payload；加 `BOOKFRIEND_RESPONSES_TEMPERATURE=off` 逃生开关 | ✅ 完成 |
| A2 | `ContextBudget.output_reserve_tokens` 只展示不参与计算 | 加入不变量校验 `compact_at + output_reserve ≤ context`，并用它收紧压缩触发线 | ✅ 完成 |
| A3 | `build_profile` / `evolve_profile_from_feedback` 无生产调用，`profile.angles` 恒空 | 上传后后台线程跑 `build_profile`；删除 `evolve_profile_from_feedback`（与 `update_reading_profile` 工具重复且规则更弱） | ✅ 完成 |
| A4 | `read_chapter` 上限 20 万字符 vs 工具预算 12 万 token；`_compact_tool_messages` 不处理 `research`/`wiki_get`/`ask_user` | 读取上限下调到与预算匹配；压缩覆盖全部工具类型；最近 2 条工具结果不压缩 | ✅ 完成 |
| A5 | 正则检索 score 恒 1.0，排序退化为文档序，与工具描述承诺不符 | 返回显式 `order` 字段，工具描述改为准确表述 | ✅ 完成 |
| A6 | `EvalRunner` delta 棘轮：失败率成为下次基线；`previous_pass_rate` 不绑探针集合 | 报告记录探针集合哈希；集合变化时 `delta=None` 且不做回归否决；只与"上次通过"的报告比回归 | ✅ 完成 |
| A7 | 流式超时沿用非流式的 120s，长推理静默段会整轮中断 | 流式单独超时 `*_STREAM_TIMEOUT`，默认 3 倍 | ✅ 完成 |
| A8 | 零覆盖：`ChatClient`/`make_client`/`_parse_responses_output`/`web_search_tools`、`probe_judge`、`verify`、`sessions`、`state`、agent 多个私有方法 | 补单元测试 | ✅ 完成 |
| A9 | `test_no_legacy` 的 `RUNTIME` 只列 12 个文件，漏掉真正硬编码书名的模块 | 改为扫描 `src/` 全部 `.py`，按"运行时模块 / 基准模块"分两组断言 | ✅ 完成 |
| A10 | `test_server.py` 直接改模块全局 `LIBRARY_ROOT` 且不回滚 | 改用 `monkeypatch` | ✅ 完成 |
| A11 | `src/bookfriend/__pycache__/deep_read.cpython-313.pyc` 残留，源码已删 | 删除 | ✅ 完成 |

### B 类：需先定归属/契约 —— **Python 可做部分已执行**

| # | 项目 | 本次动作 | 状态 |
|---|---|---|---|
| B1 | 语料与引用坐标归属 | 契约写入 3.1；**另加语料指纹**（见 D6） | ✅ 契约冻结 |
| B2 | `SessionStore.messages()` 在"压缩 + ask_user"同轮时丢失 ask 问题 | 在 `_finalize` 里把 ask 问题补进 `result.history`，使两条重建路径一致 | ✅ 完成 |
| B3 | 知识状态归属（JSONL + SQLite 读模型） | 契约写入 3.6；缓存失效缺陷已修（见 D1） | ✅ 契约冻结 |
| B4 | 切章与编码探测归属 | 契约写入 3.1（Python 独占解释权） | ✅ 契约冻结 |
| B5 | 上传失败留下永久孤儿书 | `write_book` 失败时删除已建目录 | ✅ 完成 |
| B6 | SSE 事件协议 | 契约写入 3.2 | ✅ 契约冻结 |
| B7 | 错误体格式 | 契约写入 3.3，**未改代码**（需与 Java 侧同时落地） | ⏸ 待 Java |
| B8 | CLI 与服务端用两套语料/记忆 | **只做可审计性修复**：run 产物记录实际使用的 book_root / memory_root / 语料指纹；**不改数据源** | ✅ 部分完成（数据源待决策） |

### C 类：归 Java 侧新建 —— **全部搁置**

| # | 缺口 | 现状证据 |
|---|---|---|
| C1 | 认证与授权 | 26 个路由零鉴权；CORS 固定两个 localhost 且 `allow_credentials=True`（`server.py:74-83`） |
| C2 | 多租户隔离 | `_session_or_404` 遍历所有书解析 session id，跨书可读（`server.py:214-220`） |
| C3 | 书库 CRUD 与上传限制 | `Library.delete` 无调用者、无 API、无前端入口；上传先整文件进内存才判 80MB（`server.py:572-576`） |
| C4 | 额度/计费归属 | `usage` 无"谁花的"维度 |
| C5 | 密钥管理 | key 从 `.env` 读；`ContextBudget.from_env()` 每次调用重读 `.env`，`/api/health` 每次都调它（`context.py:92`、`server.py:537`） |
| C6 | 审计与结构化日志汇聚 | 原先只有 `traceback.print_exc()`；**Python 侧本次已补 request_id + 结构化日志（见 D8）**，汇聚仍归 Java |
| C7 | 工具权限边界 | `execute` 无授权分级：`web_search` 直接出网、`update_reading_profile` 直接落盘 |

### D 类：双栈本身引入的问题 —— **Python 可做部分已执行**

| # | 问题 | 改法 | 状态 |
|---|---|---|---|
| D1 | 模块级 JSONL 缓存永不失效；外部进程追加后 Python 读旧数据并据此重建 SQLite | 缓存加文件 stamp（size + mtime_ns）校验，变化即重载 | ✅ 完成 |
| D2 | `POST /cancel` 靠进程内 `threading.Event`，多实例下可能完全无效 | 需外部状态存储 | ⏸ 待 Java |
| D3 | 知识三接口是同步 `def`，`select-prior` 可跑数十分钟，会撞 Java 网关超时 | 新增异步 job 模式（`?async=1` + `GET .../knowledge/jobs/{job_id}`），同步模式保留兼容；前端改轮询 | ✅ 完成 |
| D4 | Java→Python 无任何服务间鉴权 | Python 侧实现验签中间件（3.5），env 开关，默认关闭 | ✅ Python 侧完成 / ⏸ Java 侧待实现 |
| D5 | 契约漂移会静默通过 mock 测试 | 需 Java client 才能写 wire-level 测试 | ⏸ 待 Java |
| D6 | 重新上传会让历史 `(chapter, line)` 引用静默指向错误内容 | `book.json` 记录语料指纹（manifest + 全部章节正文的 sha256）；`journal.jsonl` 每条记录带指纹；librarian 建源时指纹不一致的条目整条跳过并告警 | ✅ 完成 |
| D7 | `cancelled` / `error` 事件不带 usage，Java 侧无从扣费 | 两条路径都补上 usage | ✅ 完成 |
| D8 | 无请求 id，跨语言排查只能靠时间戳 | request_id 中间件（透传 `X-Request-Id`）+ 结构化日志 + SSE `error` 事件带 `request_id` | ✅ 完成 |

---

## 5. 决策记录

### 本次由我做出的决定（可回退）

| # | 决定 | 理由 | 回退方式 |
|---|---|---|---|
| ADR-1 | A1 默认发送 `temperature`，并提供 `off` 开关 | OpenAI Responses API 标准支持该字段；无法本地验证 MiMo 网关是否接受，故留逃生开关 | 改环境变量 |
| ADR-2 | 删除 `evolve_profile_from_feedback` | 与 agent 的 `update_reading_profile` 工具功能重叠，且基于关键词规则、误触发风险高；保留会造成双写 | `git revert` |
| ADR-3 | 上传后**后台**生成阅读档案，不阻塞上传响应 | `build_profile` 要送 8 万字符给模型，同步会显著拖慢上传 | 改 `create_book` |
| ADR-4 | 服务间鉴权默认关闭 | 保持本地开发直通；生产由部署方设置密钥开启 | 改环境变量 |
| ADR-5 | D3 保留同步接口，新增异步模式 | 不破坏现有调用方 | 去掉 `?async=1` 分支 |
| ADR-6 | B8 只记录数据源，不改数据源 | 改变基准测量对象属产品决策 | — |

### 待你拍板（我未擅自决定）

| # | 决策 | 企业标准 | 简化 | 简化的代价 |
|---|---|---|---|---|
| P1 | 状态归属 | 会话/知识/取消信号外置到 DB 或 Redis，Python 可多实例 | 保持文件 + Python 单进程，靠 Java 侧排队与粘性路由 | 失去水平扩展与故障转移；单点故障即全站不可用 |
| P2 | 长任务模型 | 提交任务 → job id → 轮询/SSE，网关可设短超时 | 保持同步长连接 | 网关超时与 Python 900s 预算互相打架，只能靠调大网关超时兜底 |
| P3 | 语料解释权 | Python 独占切章与检索，Java 只存取文件 | Java 也实现切章/目录 | 两套切章实现，引用坐标漂移无法检测 |
| P4 | 密钥来源 | 全部从环境变量/密钥服务注入，废掉 `.env` 兜底 | 保留 `.env` | `.env` 成为绕过密钥管理的后门 |
| P5 | B8 数据源 | CLI 与服务端统一用 `data/library` | 保留两套 | 基准结果不代表线上能力 |
| P6 | 错误体 | 统一 `{code, message, detail, request_id}` | 保持 `detail` 中文串 | 前端要写两套解析 |

---

## 6. 验收标准与实测结果

基线：`afbd9d4` → 154 passed。改动后：**319 passed**（`python -m pytest -q`，4.5s）。

| 项 | 标准 | 结果 |
|---|---|---|
| 回归 | 全绿且原有 154 个测试一个不少 | ✅ 319 passed |
| 新增测试 | A8 覆盖的每个必测项都有对应测试函数 | ✅ 见第 8 节 |
| A1 | Responses payload 含 `temperature`；设 `off` 后不含 | ✅ `test_responses_payload_sends_temperature` |
| A2 | `compact_at + output_reserve > context` 时抛错；触发线留出输出空间 | ✅ `test_budget_rejects_compact_at_plus_output_reserve_overflow` |
| A4 | 任意工具类型的 observation 超预算都会被压缩；最近 2 条保持完整 | ✅ `test_tool_compaction_covers_any_tool_and_protects_recent` |
| A6 | 探针集合变化后 `delta is None` 且 `passed` 只看门槛；集合不变时仍否决回归 | ✅ `test_eval_drops_previous_rate_when_probe_set_changes` / `test_eval_vetoes_regression_on_the_same_probe_set` |
| B2 | 压缩 + ask_user 同轮后 `messages()` 仍包含 ask 问题 | ✅ `test_ask_question_survives_a_compacted_history` |
| B5 | 上传失败后 `data/library/` 不留新目录 | ✅ `test_failed_ingest_removes_the_book_directory` |
| D1 | 外部进程追加 JSONL 后 Python 侧读到新记录 | ✅ `test_jsonl_cache_sees_external_append` / `test_journal_cache_sees_external_append` |
| D3 | `?async=1` 返回 job id；轮询可拿到最终结果；同步模式行为不变 | ✅ `test_knowledge_job_runs_async_and_can_be_polled` / `test_knowledge_sync_mode_still_returns_result` |
| D4 | 无签名 401；签名正确放行；重放 nonce 401；篡改 body 401；超时间窗 401 | ✅ `test_internal_auth_*`（5 个） |
| D6 | 指纹不一致时 librarian 跳过该来源并记 warning | ✅ `test_librarian_skips_journal_from_a_different_corpus` |
| D7 | `cancelled` / `error` 事件含 `usage` | ✅ `test_error_event_carries_usage_and_request_id` / `test_cancelled_event_carries_usage` |
| D8 | 每个响应带 `X-Request-Id`；调用方传入的 id 被透传 | ✅ `test_every_response_carries_a_request_id` / `test_request_id_is_propagated_from_the_caller` |
| 前端 | `tsc --noEmit` 通过 | ✅ 无错误 |

---

## 7. 残留与风险

| 残留 | 说明 |
|---|---|
| A1 需一次真实调用验证 | 无法离线确认 MiMo 的 Responses 网关是否接受 `temperature`；若返回 400，设 `BOOKFRIEND_RESPONSES_TEMPERATURE=off` |
| D2 跨进程取消 | 仍只在单进程下有效；`_cancel_events` / `_active_sessions` / `_active_knowledge` / `_jobs` 都是进程内状态 |
| B7 错误体 | 未改，等 Java 侧一起落 |
| B8 数据源 | CLI 仍读 `NOVEL_DATA_ROOT=../v1/novels`（仓库外）+ `data/book_memory`，与服务端不是同一套；本次只让 run 产物自证数据来源 |
| `scripts/make_bookfriend_report.py` | 硬编码 `runs/bookfriend/20261205-231457` 目录，输入文件不在仓库内，当前无法独立运行 |
| 知识飞轮未闭环 | priors 全为 candidate、wiki 仅 2 条 active，说明 promote 流程从未成功跑过完整一轮 |
| 内部鉴权的 nonce 去重是进程内 | 多实例部署时同一 nonce 可在不同实例各用一次；需要 Java 侧或 Redis 提供共享去重 |
| 异步 job 结果只留最近 50 个 | 超过后旧 job 状态被清理，无法再查 |

### 本次新发现（改动过程中暴露，非原审计项）

| # | 发现 | 处理 |
|---|---|---|
| N1 | 旧的 `test_no_legacy` 只扫 12 个文件；重写为全量扫描后抓到 `novel_harness/cli.py` 硬编码 `射雕英雄传` | 归入基准白名单；属 B8 同类问题 |
| N2 | `claims.py` 的 `_KEYWORDS` 只有"烧了"没有"烧的"，"我亲手烧的"这类句子不会被抽成 claim | **未改**：属启发式调参，会影响抽取量与裁判调用成本，留给你决定 |
| N3 | `search_wiki` 默认 `status="active"`，空查询回落 `list_wiki` 时也带这个过滤 | 行为符合签名，仅记录 |
| N4 | `send_message` 的 `worker()` 若在 `try` 之外抛异常，SSE 永远收不到 `end`、会话锁不释放 | 已修：整个 worker 纳入 try/finally |

---

## 8. 本次改动清单

### 新增文件

| 文件 | 内容 |
|---|---|
| `src/bookfriend/logging_setup.py` | request_id ContextVar、日志器配置（带 request_id 的 stderr 格式） |
| `src/bookfriend/internal_auth.py` | canonical string / 签名 / 校验 / ASGI 中间件（缓冲请求体再重放，不破坏 SSE） |
| `tests/test_python_java_fixes.py` | 27 个验收测试，覆盖 A1/A2/A4/A6/B2/B5/D1/D3/D4/D6/D7/D8 |
| `tests/test_library_memory_db.py` | 20 个测试，补齐 `library.py` / `memory.py` / `knowledge_db.py` |
| `tests/test_agent_internals.py` | 35 个测试，agent 私有方法 |
| `tests/test_claims_rules.py` | 24 个测试，claim 抽取规则 |
| `tests/test_llm_client.py` | 19 个测试，`ChatClient` / `make_client` / Responses 解析 |
| `tests/test_sessions.py` | 13 个测试，`SessionManager` |
| `tests/test_verify.py` | 10 个测试，`AnswerVerifier` |
| `tests/test_probe_judge.py` | 8 个测试，`ProbeJudge` |
| `tests/test_state.py` | 7 个测试，`chat_state` |

### 修改文件

- `src/bookfriend/`：`agent.py`、`context.py`、`evaluation.py`、`ingest.py`、`journal.py`、`knowledge.py`、`librarian.py`、`library.py`、`profile.py`、`server.py`、`tools.py`
- `src/novel_harness/`：`book.py`、`config.py`、`llm.py`
- `tests/`：`test_no_legacy.py`（重写）、`test_profile.py`、`test_server.py`、`test_claims_rules.py`
- `web/src/`：`api.ts`、`components/KnowledgePanel.tsx`

### 删除

- `src/bookfriend/profile.py` 的 `evolve_profile_from_feedback` 与 `_FEEDBACK_RULES`（ADR-2）
- `web/src/api.ts` 的三个同步知识任务函数（改异步后无使用者）
- `src/bookfriend/__pycache__/deep_read.cpython-313.pyc`（源码已删的残留产物）

### 未提交

所有改动都在工作区，**未执行 git commit**。
