# V1-11a：全量 conformance + 17 E2E + 崩溃恢复 + 性能

> 状态：S0/S2 设计（2026-12-12）。代码 commit `dc63ba3`；V1-10b 已完成并推送 `db5bb58`。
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

- C01 `tests/test_harness_v1_01_*`；C02 `test_harness_v1_02a_*`；C03 `test_harness_v1_02b_*`；C04 `test_harness_v1_03_*`；C05 `test_harness_v1_04_*`；C06 `test_harness_v1_05_*`；C07 `test_harness_v1_06_*`；C08 `test_harness_v1_07_*` + web vitest；C09 `test_harness_v1_08*`；C10 `test_harness_v1_09*`；C11 `test_harness_v1_10a*` + novel pack tests；C12 `v1_10b_parity/conformance/mutations/rollback/concurrency` + `test_app_v1_10b_*`；C13 本阶段的 E2E/recovery/perf。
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
- 现有 3 个 active 会话的 ids/titles 随环境变化：E2E 不硬编码 session id，统一从 harness list 读取；无会话时用 API 创建临时会话并在 teardown 删除。
- 长会话性能受磁盘影响：合成 fixture 写入 temp 根，不计入产品数据。
