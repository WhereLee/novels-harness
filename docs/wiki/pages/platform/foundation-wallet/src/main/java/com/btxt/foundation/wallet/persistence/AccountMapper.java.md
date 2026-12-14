# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/persistence/AccountMapper.java

- sha256: 162ae5db7a9bc516fbd2bb6858882e5d9229f3f5cc42c9002acb9702dcbfe97b
- category: code
- loc: 83
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

钱包账户 MyBatis 注解 Mapper：维护 `wlt_accounts` 的可用/冻结余额，所有增减操作都是带余额条件的单条 UPDATE 并递增 version，兼作并发安全的 CAS。

## 关键实现

- `findByUserId`（L14-L19）：查 id/available/frozen/version。
- `insert`（L21-L25）：新账户余额全 0、version 0；`lastInsertId`（L27-L28）仅供插入后需要 id 的场景。
- `addAvailable`（L30-L36）：无条件加可用余额（可正可负），version+1——调用方须自行保证不产生负余额。
- `subtractAvailable`（L38-L44）：`available_credits >= amount` 条件扣减。
- `freeze`（L46-L54）：可用转冻结，条件为可用余额充足。
- `releaseToAvailable`（L56-L64）：冻结转回可用，条件为冻结余额充足。
- `consumeFrozen`（L66-L73）：直接扣减冻结余额，条件 `frozen >= frozen`。
- `consumeAvailable`（L75-L82）：条件扣减可用余额，用于后付费即时扣款。

## 依赖与契约

纯注解 SQL，依赖表 `wlt_accounts`；由 `WalletService` 调用并以返回行数 0 表达「余额不足」。唯一性契约：`user_id` 唯一（`ensureAccount` 的并发插入依赖该约束抛 DuplicateKey）。

## 风险与边界

- `addAvailable` 无下限保护（L30-L36），误传负值可把余额减为负；正确性依赖调用侧只传正数。
- `subtractAvailable`/`freeze` 等仅防「可用不足」，不防同事务内多次叠加后的语义漂移，需上层顺序编排。
- 版本号只递增不校验，不做乐观锁比较，实际并发控制靠 WHERE 条件而非 version。
