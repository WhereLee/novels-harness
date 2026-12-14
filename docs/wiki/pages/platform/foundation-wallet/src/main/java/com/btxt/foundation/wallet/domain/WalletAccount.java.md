# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/domain/WalletAccount.java

- sha256: 5cf69fcc859172bfac787f12793cb3a0a4ac5bc90b8cc482a8fa084f755c09cc
- category: code
- loc: 4
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

钱包账户的领域读模型：以 `record` 表达账户 id、用户 id、可用额度、冻结额度与乐观锁版本，是用户额度总盘的单一汇总行。

## 关键实现

- 结构（L3）：`record WalletAccount(long id, long userId, long availableCredits, long frozenCredits, int version)`，单行声明。
- 额度双桶（L3）：`availableCredits`（可扣减）与 `frozenCredits`（冻结中，如退款在途），二者互斥而非包含。
- 并发（L3）：`version` 为乐观锁版本号，说明更新走条件更新（具体语句在钱包 Mapper，本文件不含）。
- 无时间字段：创建/更新时间未进入模型。

## 依赖与契约

仅依赖基础类型。由 `WalletService.account(userId)` 返回，可能为 null；`WalletController.wallet` 在 null 时把两个额度都回填 0（L27-L29）。与 `CreditLot` 的关系是汇总与明细：账户双桶为总额，批次记录逐次授予与消耗，两者一致性由扣减/退款流程维护。

## 风险与边界

- `availableCredits` 与 `frozenCredits` 均由基本类型 long 表示，无负值保护，超扣后不会在本模型层报错。
- `account(userId)` 可返回 null，调用方若直接用 `account.availableCredits()` 会空指针；本文件不提供空对象。
- `version` 存在但本文件无配套更新语句，乐观锁是否真正生效需看在 Mapper 侧。
- 未发现显式安全风险。
