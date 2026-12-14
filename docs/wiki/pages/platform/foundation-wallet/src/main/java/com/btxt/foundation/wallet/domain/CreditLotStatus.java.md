# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/domain/CreditLotStatus.java

- sha256: 964f3901822ace3571f4aff7419f4107f8ee863038f0667063426a31ad6f0709
- category: code
- loc: 5
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度批次状态枚举：定义 `ACTIVE`、`DEPLETED`、`REFUNDED` 三个常量，描述一个 `CreditLot` 在生命周期中的三种归属状态。

## 关键实现

- 枚举声明（L3）：`public enum CreditLotStatus`，包 `com.btxt.foundation.wallet.domain`（L1）。
- 常量（L4）：`ACTIVE`（可用）、`DEPLETED`（已耗尽）、`REFUNDED`（已退款），同行声明。
- 无成员：不提供"是否可继续扣减"的判定方法。

## 依赖与契约

无 import。语义上对应 `CreditLot.status`，但 `CreditLot` 的 `status` 字段实际声明为 `String`（见同包 `CreditLot` L6），本枚举只充当取值约定的文档化载体，两者之间没有编译期绑定。退款流程据 `REFUNDED` 或消耗情况决定是否允许回冲，`WalletExceptions.RefundLotUsedException` 对应"批次已被使用"的拒绝分支。

## 风险与边界

- 枚举与实体字段类型不一致（String vs enum），拼写错误无法被编译器发现，是本文件最直接的结构性隐患。
- `DEPLETED` 与 `remaining()==0` 之间无强制同步，可能出现余量为 0 但状态仍为 `ACTIVE` 的数据。
- 三态模型无法表达"部分退款"或"冻结"，退款过的批次如何继续扣减未定义。
- 未发现其他显式安全风险。
