# platform/foundation-wallet/pom.xml

- sha256: 6d703df385e71cfdccf3e58bf5efe9d532e319231fb19592db05361ee73ee245
- category: config
- loc: 30
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

钱包/积分域模块 POM：依赖 foundation-common 与 MyBatis，承载余额、积分批次、支付/令牌记账等能力的编译单元，被 payment 与 quota 共用。

## 关键实现

- 内部依赖（L14-L18）：`foundation-common`，`${project.version}`。
- 持久层（L19-L23）：mybatis-spring-boot-starter 4.1.0，显式钉版本。
- 测试（L24-L28）：spring-boot-starter-test（test）。
- 无 build 段、无 micrometer：计量点不在本模块声明。

## 依赖与契约

依赖方向 wallet → common；下游为 foundation-payment（pom L24-L28）与 foundation-quota（pom L19-L23），二者都通过本模块完成扣减/冻结类记账。配套 schema 为 `V3__wallet.sql`（wlt_accounts 余额与 `available_credits>=0`/`frozen_credits>=0` 两个 CHECK 约束、wlt_credit_lots 批次、wlt_pay_txns/wlt_pay_entries 与 wlt_token_txns/wlt_token_entries 双套流水）。CHECK 约束是余额非负的数据库级契约，依赖 MySQL 8.0.16+ 才生效。

## 风险与边界

- 流水表的 `idempotency_key` 唯一约束是重复扣减的最后防线，应用层仍需在冲突时返回确定结果（本 POM 不体现事务边界）。
- 记账表无外键，txn 与 entry 的引用完整性由应用保证。
- mybatis starter 版本在多模块重复声明；未发现其他显式风险。
