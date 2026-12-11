# V1-11a Verification Contract（C1–C10）

> 审查对象：V1-11a（conformance 全矩阵、17 E2E、崩溃/重启/多标签、性能、S9 接线）。
> 代码基线：`5178aca`（Round 1 修复提交）；产物目录 `docs/harness-v1/V1-11a-*.json`。
> 原则：结论从代码与可复跑证据出发，不从文档自述出发；每项 claim 需给出文件/行号或可执行反例。

**Evidence** — `packages/api/gateway/src/stream-protocol.ts:7-17`

```ts
export const REMOTE_STREAM_MUX_PATH = '/api/remote.mux'
export const REMOTE_EVENT_STREAM_PAYLOAD = { args: {} } as const
```

## C1 Conformance 矩阵真实性

- `scripts/v1_11a_conformance.py` 的 seed→文件映射与 `CONFORMANCE-SEEDS.md` 的 C01–C13 一致；每组 `collected == passed + failed + skipped`。
- 允许的 skip 仅 `test_harness_v1_02b_live.py` 的 `RUN_LIVE_LLM` gate，数量与原因写入产物。
- C12/C13 的 artifact 检查必须验证 `status=passed` 或等价计数（parity: failed=0 且 passed=total）。
- 反例：映射错组（例如 C07 跑成 V1-05 文件）、collected 与明细不符、未解释 skip。

## C2 17 E2E 与端点迁移

- `web-next/e2e/{mobile,reader,stream-states,visual}.spec.ts` 共 17 个 test，0 skip；三份重写 spec 不出现已删除的 `/api/sessions/*` 读写与 SSE 续流。
- mux mock 帧形状与 `src/bookfriend/harness/api/{contract,mux}.py` 一致：`open` 带 `contractVersion/sessionId/seq/header/projections`；`item` 补丁含 `key/stateVersion/viewSchema/value`；accept 需要 `generation+seq`。
- 反例：spec 仍 mock 旧 SSE；mock 快照 seq 与客户端 cursor 不一致导致“假绿”；用 skip 掩盖缺会话。

## C3 崩溃冷读

- 临时库写入 `turn/start` 无 `turn/end` 后关闭句柄；新实例 bootstrap 冷读 status=`interrupted`，`active_turn=0`，磁盘无 `turn/end` 且冷读后字节不变（只读不回写）。
- 反例：冷读把 closer 写回磁盘；journal 过滤掉 interrupted turn。

## C4 重启与墓碑

- 删除后 tombstone `<id>.deleted` 存在；重启前后 `book_sessions`/journal 计数一致；已删会话 journal 抛 404/KeyError，日志文件不复活。
- 反例：bootstrap 跳过墓碑失败；删除只删内存。

## C5 多标签 mux 一致性

- 两个真实 `/api/remote.mux` 客户端 open+accept 同一会话；一次 `clear_pending_asks` 提交后两端收到相同 `seq` 与相同 patch 列表；最终 snapshot 的 transcript/pendingAsk 一致。
- 反例：一个连接未 accept 仍收到推送（违反 baseline 语义）；两端 seq 不同。

## C6 性能预算

- 首帧（warm server，DOM 到 composer 可见）≤2000 ms；首 token（`RUN_LIVE_LLM=1`，POST→首个含文本 assistant 投影）≤30000 ms；合成 300 turn 会话 snapshot ≤2000 ms、journal ≤1500 ms、list ≤500 ms。
- 每次测量 3 次，任一单次（max）超预算即失败；记录三次采样、p50 与 max，不以平均值掩盖。live 未开启时必须显式 `skipped` 且不计入通过。
- 反例：去掉慢轮次只报最快；300 turn fixture 实际不满 300 turn。

## C7 S9 浏览器与后端 trace

- 真实服务器 + mux 驱动：turn1 `completed` 且 journal `ok`；turn2 取消后线上终态 `aborted`（journal `cancelled`），trace ≥20 帧且落盘。
- 内置浏览器：发送后流式上屏；工具阶段取消（assistant 无 text）仍渲染“这次已停止。”（D-89），不出现“（没有返回内容）”占位；无横向溢出、无 console error。
- 反例：只验证有半截文本的取消；ui-gate 产物与代码行为不符。

## C8 证据绑定与安全

- 每份产物 provenance：`commit`=代码提交、`dirtyCode=false`、`command` 可复跑；产物不含 API key/签名/完整 prompt。
- 反例：在 dirty 树上生成证据；把 `prompt_tokens` 等指标误报为泄漏或反之漏报真实 secret。

## C9 文档与状态一致

- `STATE.json`、`docs/开发404.md`、`V1-11a-conformance-e2e.md`、`DECISIONS.md`（D-89）互不矛盾；V1-11b 未开始。
- 反例：文档宣称 17/17 而产物缺失/失败；STATE 的 last_commit 与阶段提交不符。

## C10 回归

- 全量 `pytest`、`ruff`、web `vitest`、`build`、`test:e2e` 均为绿；任何 skip 必须是 live gate 并计数。
- 反例：全量 pytest 数量少于 seed 合计且未解释。

## 审查轮次与裁决

- **Round A（规格优先盲测）**：只读合同与冻结产物，在 `%TEMP%` 写独立探针复跑 C1–C10，不读实现细节；输出 blocker/major/minor 与最小反例。
- **Round B（实现感知对抗）**：读 `21b31a6..44576ab` 的代码与测试，构造变异/竞态反例攻击 C2/C5/C7/C8。
- **Round C（证据审计）**：逐份 artifact 核对计数、哈希、provenance 与文档一致性。
- 裁决：blocker 必须有最小可复现反例；blocker 修复后重跑受影响证据并复审；连续两轮 blocker 未收敛才停下报告。
