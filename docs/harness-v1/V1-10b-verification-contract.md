# V1-10b Verification Contract

> 责任：审查由独立 agent 全权执行；人不参与逐轮复审、签字或放行批准。
> 冻结方式：本文件 + clause 表哈希在 Round 6 开始前固定；后续审查只按 clause 判定，不接受“代码看起来一致”。
> 依据：`docs/开发404.md` §6、§7、§10；D-51~D-75。

## 1. 保证与必需证据

| 条款 | 保证（可证伪） | 必需证据 | 阈值 |
|---|---|---|---|
| C1 | 98 份保留会话新旧读面完全 parity | `scripts/v1_10b_parity.py` 逐 session 差分：messages、每 turn citations、turn/answered/interrupted、status、pending_ask、title | 98/98，0 diff |
| C2 | hidden/cancelled/error/stale 语义与旧读路径一致 | 逐类 fixture：隐藏文本保留在 `legacy/turn`、不产生可见消息、不发 `ask/request` | 每类至少 1 条；0 反例 |
| C3 | history 替换锚点正确，含 system/developer | 锚点前后事件序列快照；锚点前 turn 只计数不可见；system/developer 进入模型可见/上下文事件 | 0 未解释差异 |
| C4 | compaction 原始记录可导出、可回滚 | 导入→导出→再导入 roundtrip 差分；导出保留 `legacy/compaction` 原记录顺序 | 0 字段丢失 |
| C5 | 悬挂 turn / snapshot-only pending 正确 | 启动恢复不伪造 `turn/start`；导出写回 `turn_start`+`turn_snapshot`；pending_ask 扫描一致 | 0 反例 |
| C6 | submit/delete/replace/clear 无丢失写、无 use-after-close | 屏障驱动交错：submit vs delete、open_runtime vs end_replace、clear_pending_asks vs delete/import | 0 丢失、0 500、0 复活 |
| C7 | 删除与墓碑语义正确 | 删除写墓碑、列表/bootstrap/journal 跳过；忙时 409、未知 404；重启后不可见 | 每路径至少 1 条 |
| C8 | 旧路由已删、无双栈；回滚只靠导出 | 路由表扫描无旧聊天端点；`BOOKFRIEND_HARNESS` 无实现；导出回滚演练 | grep=0；演练通过 |
| C9 | 证据不含密钥/签名/完整 prompt | 产物自动扫描 key/signature/prompt 字样；live smoke 仅在 `RUN_LIVE_LLM=1` | 0 命中 |
| C10 | 证据与最终提交绑定 | 每个 artifact 记录 commit SHA、命令、生成时间；源文件 mtime 不晚于证据 | 四元组齐全 |

## 2. 审查分轮（不减少轮次，改变每轮职责）

### Round A：规格优先验证者（不看实现）

- 输入：本 contract、公开接口、旧读面契约；不读实现、不读实现者叙述、不读实现者测试。
- 输出：可执行探针（parity、事件断言、并发交错、导出 roundtrip），冻结哈希后再进入 Round B。
- 目的：回答“只按规格，什么输入序列能证明它错”。

### Round B：实现感知的对抗验证者（只读代码）

- 输入：实现 + 已冻结的 Round A 探针。
- 输出：仅反例（输入/观察/违约条款），不给修复方案；不得修改代码。
- 必做变异（临时副本，逐个注入并确认探针失败）：
  - M1 `cancelled` 映射回 `completed`
  - M2 history 锚点改为第一个 current 指纹记录
  - M3 hidden turn 发出 `ask/request`
  - M4 丢弃 `storedCitations`
  - M5 去掉 `_deleting` 提前占位
  - M6 去掉 `submit` 对 `_replacing` 的二次检查
  - M7 把 snapshot-only pending 导出为普通 `turn/start`
  - M8 投影层去掉逐条 `turnStatus`
- 任一变异存活 = 对应条款证据不足，直接 blocker。

### Round C：证据审计者（验证“验证者”）

- 在最终 commit 的全新工作区执行冻结探针。
- 断言“收集数 = 执行数 = 通过数 + 失败数”；skip、collection error、未执行一律 fail。
- 核对 artifact 的 commit/hash/mtime/命令；独立复现每个 blocker；不能复现的降级为待定。
- 目的：回答“证据是否真的跑了、跑的是不是这一版”。

### 裁决

- 分歧只由最小可复现反例裁决，不由“我觉得”。
- 能复现但暂不修的登记残余风险；不能复现的不得计入 zero_blocking。

## 3. zero_blocking 定义

- 每条 clause 有证据且达到阈值；
- 每个 blocker 有最小复现；
- 每个关键修复有“变异后探针失败”的证明；
- 所有证据与最终 commit 绑定；
- 未覆盖项明确写“未验证”，不得默认通过。

## 4. 当前状态

- Round 5 发现：ask/failed 最终状态 parity 矛盾（blocking）、refused sessionList 状态、无引用 observed_spans 导出丢失、删除/读取竞态、Corrupt 误映射 409。
- 修复：D-74（legacyStatus 读面/导出分离）、D-75（observed_spans）；`jsonl.list` 跳过已消失文件；`book_sessions`/`clear_pending_asks` 跳过删除竞态；`CorruptSessionError`→500。
- Round 6 发现（已修复，D-76~D-82）：C5 snapshot 字段丢失；C10 provenance/STATE 陈旧；F4 journal `SessionNotFoundError` 500；F5 无 meta pending_ask 反推；F6 journal failed→error；C3 history tool 角色；C9 `prompt_tokens` 误报；parity 行膨胀。
- Round 7（最终 A/B/C）：Round A 发现 `probe_c1` 载荷断言缺陷（假 blocker）；Round B 发现 journal 逐 turn 指纹回归（D-86）并确认 M1–M8 8/8 killed；修复后 C1–C9 PASS。
- C10：全部执行 artifact 在代码 commit `dc63ba3` 的干净树重生成（`dirty/dirtyCode=false`，`codeCommit=dc63ba3`）；trace 由 `V1-10b-trace-provenance.json`（sha256/帧数/字节/命令/commit）绑定；`V1-10b-evidence.json` 在最终 docs 树上按 `scripts/audit_evidence.py` 刷新 commit/codeCommit/command/generatedAt。
- C6 增补 clear_pending_asks vs import 屏障（6 探针 + 13 pytest）；探针 suite 重冻 revision 2（D-88），7/7 exit 0。
- Round C2 复核 C10 后写 gate/ledger，进入 S9/S10/S11。

**Evidence**: `docs/开发404.md:409-424`

```text
审查不是"再读一遍"，而是由独立于构建者的验证者产出可复现证据。构建者自证、构建者测试、构建者叙述均不作为放行证据。
**责任归属：审查由 agent 全权负责。** 主 agent 负责编排、修复与文档同步；Round A/B/C 由独立子 agent 执行；合同由编排 agent 从 404 与本 V1 契约派生并冻结；blocker 由最小可复现反例裁决，不由人逐轮复审、签字或批准放行。
```
