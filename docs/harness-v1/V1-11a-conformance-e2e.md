# V1-11a：全量 conformance + 17 E2E + 崩溃恢复 + 性能

> 状态：S0–S6 + Round 1 审查修复完成（2026-12-12）。代码提交 `bc3552c`；17/17 E2E 0 skip、C01–C13 全绿（C07 51 项、C13 6 项回归 + 6 份证据）、recovery 22/22、性能 3 采样全达标（首帧 max 884ms、首 token max 2495ms、300 turn snapshot 10ms）；Round 1/2 的 blocker 已修并重跑证据；Round 3 终审判定 1 blocker（客户端未完成 resync 闭环）与 end_replace 读模型丢失，已修复并在同一提交重跑全部证据；Round 4 修复 end_replace 重建读模型的并发竞态（NEW-1/NEW-2）；Round 5 修复替换期间注销导致 accepted 流收到 `end(session-ended)`（改为原位替换读模型，D-92），待 Round 6 确认与 S10/S11。
> 事实来源优先级：DSH 源码 > wiki > 404 > 代码现状。DSH pin `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。

## 1. 目标

- 兑现 CONFORMANCE-SEEDS `C13`：DSH 行为全矩阵 + 17 个 E2E + 崩溃/重启/多标签 + 首帧/首 token/长会话性能。
- 把 `web-next/e2e/{mobile,reader,stream-states}.spec.ts` 从已删除的旧 `/api/sessions/*`/SSE 迁移到 harness 控制面（`/api/harness/*` + `/api/remote.mux`），并真实运行 Playwright。
- 产出四个可复跑 artifact：`V1-11a-conformance.json`、`V1-11a-e2e.json`（含 trace）、`V1-11a-recovery.json`、`V1-11a-perf.json`，均带 provenance。

## 2. 非目标

- knowledge eval/prior 路径迁移与 `agent.py` 删除 → V1-11b（D-57/D-65）。
- 新增产品功能；不改变已冻结的 projection/mux 契约。

## 3. S0 范围裁决

V1-11 拆为 11a（本文件：验证矩阵/E2E/恢复/性能）与 11b（knowledge policy 拆分 + DELETE-LIST 清空）。范围过大（17 E2E 重写 + 全矩阵 + 性能 + 旧 agent 迁移），按 404 S0 规则拆分；全部原定范围保留。

## 4. 证据

- CONFORMANCE-SEEDS `C01-C12` 行与各 V1 文档 `7b` 节；`C13` 为本阶段行。
- 前端控制面：`web-next/src/harness/sessionsApi.ts`（list/create/delete）、`runtime.ts`（submit/cancel）、`transport.ts`（`/api/remote.mux`）、`HarnessBookPage.tsx`（产品页）。
- 服务端：`/api/harness/books/{book_id}/sessions`（GET/POST）、`/api/harness/sessions/{id}`（DELETE）、`/api/harness/sessions/{id}/messages`（POST）、`/api/remote.mux`。
- 冷读恢复：`src/bookfriend/harness/session/jsonl.py:264/280` 对 open turn 合成 interrupted closer（不写回）。

## 5. E2E 设计（17 个，保持原文件名与数量）

| 文件 | 数量 | 迁移点 |
|---|---|---|
| `mobile.spec.ts` | 1 | 会话挑选改 `/api/harness/books/{id}/sessions`；抽屉按钮 `会话列表`/`关闭` |
| `reader.spec.ts` | 10 | 会话挑选/创建/删除改 harness 端点；删除后可读 face 用 `GET /api/sessions/{id}/journal` 断言 404 |
| `stream-states.spec.ts` | 5 | 用 `page.routeWebSocket('**/api/remote.mux')` + `page.route('**/api/harness/sessions/*/messages')` 驱动投影；不再 mock SSE |
| `visual.spec.ts` | 1 | 书架布局快照（不改端点） |

`stream-states` 5 个场景（名字保留，语义迁移）：

1. `ask card offers options and sends the chosen one`：POST 后推 `pendingAsk` 投影 → 点选项再次 POST → 推 transcript 最终答案。
2. `cancelled turn shows continuation and can resume` → 改名 `cancelled turn renders stopped state and keeps partial text`：推 `turnStatus=cancelled` 的 assistant 消息，断言 `这次已停止。` 与半截文本；不再有旧恢复按钮。
3. `truncated stream resumes with Last-Event-ID` → 改名 `reconnect after dropped stream reloads without duplicate bubbles`：mock socket 主动关闭，客户端重连后发送完整 snapshot，断言答案只出现一次（取代已删除的 SSE 续流）。
4. `active turn snapshot reattaches after reload`：snapshot 带 `activeTurn` running + 半截文本与 `sessionList.active_turn=1`，reload 后断言 `在翻书…` 与半截文本。
5. `error event shows a retry action` → 改名 `error turn shows failure note`：推 `latestTurn.status=error` 与 assistant `turnStatus=error`，断言 `这次没有答好。`（新 UI 无旧重试按钮）。

Mock 契约：`open` 回 `{type:"open",generation,seq:0,snapshot:{contractVersion,sessionId,seq:0,header,projections:{transcript,sessionList,activeTurn,latestTurn,pendingAsk}}}`；`item` 帧为 `{type:"item",generation,seq,patches:[{key,stateVersion,viewSchema,value}]}`。测试不发真实 LLM 请求。

## 6. Conformance 全矩阵（C01-C13）

`scripts/v1_11a_conformance.py` 按 seed 聚合：

- C01 `tests/test_harness_v1_01_*`；C02 `test_harness_v1_02a_*`；C03 `test_harness_v1_02b_*`；C04 `test_harness_v1_03_*`；C05 `test_harness_v1_04_*`；C06 `test_harness_v1_05_*`；C07 `test_harness_v1_06_*` + `test_api_{mux,client_stream,reconnect,fastapi,contract,controller}.py`；C08 web vitest（V1-07 无 Python 测试文件）；C09 `test_harness_v1_08*`；C10 `test_harness_v1_09*`；C11 `test_harness_v1_10a*`；C12 `test_app_v1_10b_*` + parity/conformance/mutations/rollback/evidence-scan artifacts；C13 `test_harness_v1_11a_*` + e2e/recovery/perf/browser/ui-gate/trace artifacts。
- 运行方式：每组 `python -m pytest -q <files>`，要求 collected=executed=passed+failed，skip 仅允许显式 live-LLM gate 且计入报告；失败即 artifact `failed`。
- artifact 记录每组 node IDs 数、exit code、stdout 摘要与总计时。

## 7. 崩溃/重启/多标签（recovery）

- 崩溃：向一个临时会话追加 `turn/start` 但无 `turn/end`，关闭 handle；新建 `ProductionHarness`（bootstrap）后冷读，断言合成 `turn/end reason.kind=interrupted`、journal 状态 interrupted、磁盘事件未改写；删除后墓碑跨重启不可见。
- 重启：两个 harness 实例先后 bootstrap，`book_sessions`/journal 计数一致；墓碑文件存在时列表/journal 跳过。
- 多标签：两个 `/api/remote.mux` 客户端订阅同一会话；通过 `clear_pending_asks`（写 `ask/resolved`）触发一次事件，断言两客户端都收到同一 seq 的 patch 且最终 snapshot transcript/pendingAsk 一致。

## 8. 性能预算（本机 127.0.0.1，warm server）

- 首帧：Playwright `goto(/books/{id}/sessions/{sid})` → composer 可见 ≤ 2000 ms（已有 20+ 消息的会话，无 LLM）。
- 首 token（live，仅 `RUN_LIVE_LLM=1`）：POST `/messages` → 首个含文本的 assistant item 帧 ≤ 30000 ms；属性记录 provider/model/实际耗时。
- 长会话：合成 300 turn 会话，`projection snapshot` ≤ 2000 ms、`journal_entries` ≤ 1500 ms、`book_sessions` ≤ 500 ms。
- 超预算即 artifact `failed`；不得用平均值掩盖单次超时（记录 p50/last）。

## 9. 测试与证据计划

- `python -m pytest -q`（全量）+ `python -m ruff check src scripts tests`。
- `cd web-next && npm test -- --run`（vitest）+ `npm run build` + `npm run test:e2e`（22+ 前端单测、17 E2E）。
- `python scripts/v1_11a_conformance.py` / `_recovery.py` / `_perf.py`（live 部分仅 `RUN_LIVE_LLM=1`）。
- artifact 全部带 `scripts/evidence_provenance.py` provenance；E2E 用 Playwright trace（`retain-on-failure` + 运行 JSON reporter）。

## 10. 退出标准

- 17/17 E2E 通过（0 skip）；C01-C13 每 seed 有执行证据且 0 未解释差异；崩溃/重启/多标签通过；三项性能均 ≤ 预算；全量 pytest/ruff/vitest/build 绿；证据与最终 commit 绑定；3 轮独立审查 zero_blocking；S9 浏览器 + 后端 trace；S10/S11 文档与推送。

## 11. 风险

- Playwright `routeWebSocket` 与 mux 重连时序可能不稳定：以固定 generation/seq 与显式等待收敛；失败时保留 trace。
- 现有 3 个 active 会话的 ids/titles 随环境变化：E2E 不硬编码 session id，统一从 harness list 读取；引用/长回答 fixture 取自当前书库的真实会话，套件要求 `RUN_LIVE_LLM=1` 且书库已导入，缺失时显式失败（不跳过、不伪造），与 C03 live gate 口径一致。
- 长会话性能受磁盘影响：合成 fixture 写入 temp 根，不计入产品数据。

## 12. 执行记录（S4–S9，2026-12-12）

### 12.1 结果摘要

| 证据 | 结果 |
|---|---|
| `V1-11a-e2e.json` | build + Playwright 17/17，0 failed，0 skipped，trace=retain-on-failure |
| `V1-11a-conformance.json` | C01–C13 全 passed（15 seed 行）；C03 4 skips 均为 `test_harness_v1_02b_live.py` 的 RUN_LIVE_LLM gate（脚本校验 reason）；C07 51 项；C08 vitest 72/8 files；C13 6 项回归 + 6 份证据（全部 commit=bc3552c、dirtyCode=false） |
| `V1-11a-recovery.json` | crash 5/5、restart/tombstone 5/5、multi-tab 12/12（真实空闲路径 + 未 accept 不推送） |
| `V1-11a-perf.json` | 首帧 [511,884,410] ms（62 消息会话）、首 token [2495,1248,1262] ms（live，mimo-flash）、300 turn snapshot [10,9,8]、journal [31,42,32]、list [36,59,50] ms |
| `V1-11a-browser.json` + `V1-11a-trace.jsonl` | 入帧 25 / 出帧 2，turn1 completed/journal ok，turn2 线上 aborted（journal cancelled）；trace 已脱敏（cwd/书名/问题/正文） |
| `V1-11a-ui-gate.json` | 内置浏览器：流式上屏、停止按钮、每轮一条“这次已停止。”、无占位、overflow 0、console error 0 |

### 12.2 S6 自审（按 DSH 语义）

- mux accept：`MuxConnection._accept` 校验 `generation` 与 `seq == baseline_seq`；多标签探针走真实空闲路径（bootstrap 读注册、无 runtime），先 open+accept 再触发 `clear_pending_asks`，确认两端只在 accept 后收到相同 seq，且第三个未 accept 连接收不到任何帧；E2E mock 同样校验 accept 并只在 accept 后广播。
- 冷读不回写：`jsonl.py:264-289` 读路径合成 closer，写路径才 append；探针按字节比较冷读前后的日志内容。
- 墓碑：删除写 `<id>.deleted` 并跳过 unlink 日志（D-63）；重启探针验证 post-delete 视图与 tombstone 持久。
- E2E mock 契约与 `harness/api/contract.py` 对齐（`viewSchema`、`stateVersion`、`open.snapshot.projections`）；重连快照沿用已收 seq，避免 store 拒绝 equal-generation baseline。
- 性能探针首帧/首 token/长会话均记录 3 次采样（samplesMs + p50 + max），预算按单次最大判定；live 首 token 仅 `RUN_LIVE_LLM=1`，未开启时显式 skipped 且不计入通过。
- S9 发现并修复 D-89：取消发生在工具阶段（assistant 无 text）时旧 `readerMessages` 整条丢弃，用户无停止反馈；修复后空文本终态仍渲染停止提示。Round 1 进一步发现同一轮多个工具步会重复提示，按 D-89 改为每轮一条，E2E 覆盖同轮双空条目，内置浏览器 gate 实测 1 条；Round 2 补齐 interrupted/aborted 行的停止提示，并在基线缩短时以 `resync` 结束流（D-91）；Round 3 发现 D-91 只完成服务端一半，补上客户端 `end(resync)`/`STALE_CURSOR` 重连与回退 baseline 接受，并修复替换正文后整本书会话读模型被移除（D-92）、零 assistant 条目取消无提示、取消失败冻结实时流；UI gate 证据改为逐项布尔校验，E2E 增加零条目取消用例；Round 4 发现并修复重建读模型与提交/删除的竞态（整个重建循环置于 harness 锁内，NEW-1/NEW-2），补并发回归测试；Round 5 再修替换期间注销断流，新增 accepted 流存活回归。
- D-87（非 submit turn 的导出指纹）仍按登记保留到 V1-11b 的 knowledge 路径迁移时验证。

### 12.3 残余风险

- Playwright `routeWebSocket` 对 generation/seq 的时序敏感：已用“快照 seq=当前 seq”和固定 generation 收敛；trace retain-on-failure 保留失败现场。
- 长会话预算受机器负载影响：fixture 写入 temp 根，三次测量取单次最大；若未来 CI 更慢需按环境调整预算而不是改口径。
