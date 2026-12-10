# Harness Phase 1：session / event / projection 内核

> 基于 `docs/dsh-wiki/` 的目标架构，Phase 1 先实现“事实层”，不碰现有 API、前端和 agent loop。
> 目的：先有一个可回放、可恢复、可投影、可导入旧数据的 session 内核，再让后续 loop/API/UI 接上来。

## 已实现

代码目录：

```text
src/bookfriend/harness/
  events.py       typed event envelope、surface 规则、derive_messages
  session.py      append-only Session、compaction replace、崩溃尾部 repair
  store.py        JSONL persistence、flush、torn-tail 截断
  projections.py  transcript / sessionList / activeTurn 纯投影
  legacy.py       旧 turn-level JSONL 导入
  cli.py          inspect / replay / import-legacy
```

### 事件模型

- `SessionEvent`：`seq`、`time`、`type`、`data`、`surface_op`、`source_event_seqs`。
- `user/message`、`assistant/message`、`system/message`、`tool/result` 必须带 `surface_op`。
- `replace` 必须带 `source_event_seqs`；被 shadow 的节点只从派生 history 移除，raw log 保留。
- 所有 `data` 在 append 时经 JSON roundtrip，非无损 JSON 直接拒绝。
- `derive_messages()` 从 surface 派生模型历史。

### 持久化

- 每个 session 一个 JSONL：第一行 header，之后每行一个 event。
- `append` 写 buffer；`flush` 是 fsync durability barrier。
- `open` 读取最长有效前缀；torn last line 会被截断并重写。
- 未闭合 turn 自动补：
  - 未完成 tool call 的 `tool/result`（`TOOL_OUTCOME_UNKNOWN`）；
  - `step/end`（如果有 open step）；
  - `turn/end {reason: interrupted}`。
- 当前是单进程实现；接口保留以后换 SQLite/lease 的位置。

### 投影

- `transcript`：surface 的 messages。
- `sessionList`：标题、message_count、answered_count、active_turn_id、status、updated_at。
- `activeTurn`：当前正在跑的 turn；`turn/end` 后为 `None`。
- `latestTurn`：最后一轮的 turn_id、question、status、text、reasoning、last_event_seq、started_at，包括 interrupted/partial。

### 旧数据导入

`bookfriend.harness.legacy.import_legacy_session()` 把旧 `turn_start` / `turn_snapshot` / `turn` / `compaction` 转成新事件：

- final turn → `turn/start` + `user/message` + `assistant/message` + `turn/end`；
- open turn → 保留 snapshot 草稿，标 `interrupted`，补 `turn/end`；
- `trace` / `tool_trace` / `usage` / `citations` 保留在 assistant event 的 metadata；
- `compaction` 保留为 log-only `compaction/summary`。

## 使用

```bash
# 导入旧 session
python -m bookfriend.harness.cli import-legacy \
  data/books/<book>/sessions/<id>.jsonl \
  /tmp/<id>.harness.jsonl \
  --book-id <book>

# 查看投影
python -m bookfriend.harness.cli inspect /tmp/<id>.harness.jsonl

# 逐事件回放
python -m bookfriend.harness.cli replay /tmp/<id>.harness.jsonl
```

## 测试

`tests/test_harness_session.py` 覆盖：

- append / derive / projection；
- surface op 校验、非 JSON 拒绝；
- compaction replace；
- JSONL roundtrip + interrupted repair + tool result；
- torn tail 截断；
- legacy import（final + open turn）。

当前：`6 passed`；全量后端 `375 passed`，ruff clean。

## 明确未做

- 没有接入现有 `server.py` / `BookPage`；
- 没有实现新的 AgentLoop / LLM adapter / ToolRegistry；
- 没有 shadow write；
- 没有 SQLite backend / 多进程 lease；
- 没有 subagent/job/compaction engine。

下一步（Phase 2）才是把 `run_question` 的 loop 拆到 `harness/agent`，把 `BookTools` 挂到 ToolRegistry，并让现有 API 同时写新日志做对照。

> 后续：Phase 2 的离线核心（ToolRegistry / LLM seam / AgentLoop）已见 [`HARNESS_PHASE_2.md`](HARNESS_PHASE_2.md)。
