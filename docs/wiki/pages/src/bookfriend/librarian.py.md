# src/bookfriend/librarian.py
- sha256: 8dcb01e7c9cfddf08726053f25138c37830cf955ab2b94cc6476123becb9131f
- category: code
- loc: 995
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 离线整理器：按 Journal 游标增量抽取候选 Wiki 与阅读先验并写入知识库（L780-L928）。
- 组装带原文片段与长度预算的提示，控制批量与条目上限（L287-L432）。
- 用第二轮 LLM 核对候选 Wiki 是否被原文直接支持，并据此降级或丢弃（L434-L557）。
- 维护 `librarian.json` 的游标与最近 20 次运行记录（L232-L285）。

## 关键实现
- 常量（L52-L58）：每批 12 条、来源 24000 字符、输出 6000 token、回答提示 3000 字符、Wiki 20 条、先验 3 条、告警 20 条。
- `LibrarianRunner.__init__`（L209-L230）：在 `record.knowledge_root` 下定位 journal.jsonl、知识库与 state 文件。
- `_build_sources`（L287-L364）：由 citation 的章/行取前后各 3 行原文，按 `(chapter,start,end)` 去重为 S1..Sn；预算耗尽时把已有引用却拿不到来源的条目计入 `starved`。
- `_answer_for`（L366-L381）：摘要被截断时回读旧 `.jsonl` 会话取完整回答并缓存到 `_session_turns`。
- `_build_messages`（L383-L432）：拼 `[Journal]`、`[原文片段]`、现有 active Wiki digest 与 active 先验，并要求只输出 JSON。
- `_filter_wiki`（L508-L557）：逐条取核对结论；无结论或 false 跳过，uncertain 降为 low，`corrected_claim` 非空则替换 claim。
- `_load_payload`（L572-L598）：解析失败时追加一轮“重出 JSON”提示，两次都失败才抛错。
- `_apply_wiki`（L600-L674）：`_stable_id("wiki", book, page, claim)` 生成 id；不存在则 create，candidate 则 upsert，其他状态跳过并记为 skipped。
- `_apply_prior`（L676-L747）：内容为空或超 800 字跳过；evidence 转成 `source:章:起-止`，id 由 book 与内容派生。
- `run`（L780-L928）：用 `since(cursor)` 取新条目，按状态与语料指纹过滤；出现 starved 时截断批次且不推进游标；dry_run 只回显 prompt。
- `main`（L967-L991）：加载 env、按 `--library-root` 取书、非 dry_run 强制要求 API key，输出 JSON 并用状态决定退出码。

## 依赖与契约
- 依赖 `novel_harness`（Book/config）、`.harness.llm.compat.make_client`、`.journal.JournalStore`、`.knowledge`（KnowledgeStore/WikiEntry/PriorVersion/write_json_atomic）、`.library`、`.usage.Usage`。
- 状态文件 `knowledge/librarian.json` 含 `last_journal_id`、`updated_at`、`runs`（截断保留 20 条）；运行结果 `LibrarianResult` 经 `asdict` 输出。
- LLM 契约：system prompt 见 L60-L125，输出必须是单个 JSON 对象，字段为 `wiki`、`priors`、`notes`。
- CLI 参数：`--book`、`--library-root`、`--model`、`--max-entries`、`--dry-run`；退出码 0 表示 ok/noop/dry_run。

## 风险与边界
- 导入区在 L21-L23 有额外空行与重复分组，属风格问题，不影响行为。
- `_parse_json` 取首个 `{` 到最后一个 `}`（L187-L191），模型输出含多个对象时会解析失败或误取区间。
- 缺少语料指纹的 Journal 仅告警后继续处理（L809-L819），可能引用已失效坐标。
- 单次 `run` 捕获全部异常只写 state（L916-L928），调用方无法区分失败阶段。
- `_apply_prior` 的 `evidence_ids` 只保留 `source:章:起-止` 字符串，不保存片段原文。
- 未发现其他显式风险。
