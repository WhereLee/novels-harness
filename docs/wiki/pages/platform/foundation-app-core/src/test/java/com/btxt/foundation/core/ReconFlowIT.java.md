# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/ReconFlowIT.java

- sha256: 837f81d9f55f097858f4705c30d24f17f329e39ca1a050f240180456ebdca14c
- category: test
- loc: 94
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

对账（reconciliation）能力：正常账本下 `ReconService.run` 报 OK；人为插入一条孤立流水后必须报 MISMATCH 且只报告、不自动修复用户可用余额。

## 关键实现

- `reconDetectsMismatchWithoutRepair`（L71-L93）单方法三段式：
  - 造数（L73-L78）：注册 reconuser、发放 100 额度、预约 50 后以 4000 token 结算（默认定价换算 4 额度；`UsageCommand` 末两位 provider/model 传 null 走 `findDefault`），得到可用余额 96 的干净账。
  - 健康态（L80-L82）：`recon.run("test")` 返回 `status=OK`，钱包可用 96。
  - 破坏与恢复断言（L84-L92）：用 `JdbcTemplate` 直插 `wlt_token_entries`（`txn_id=0, account_code='USER_CREDIT', direction='C', amount_credits=50`）制造不平衡；再次 `run` 得 `status=MISMATCH`、`diffJson()` 含 `"ok":false`、`recon.latestStatus()` 为 `MISMATCH`，而钱包可用额仍为 96——明确"检测但不修复"。
- 依赖注入：`AccountService`、`WalletService`、`QuotaService`、`ReconService`、`JdbcTemplate`、`Clock`（L53-L69），结算命令直接 new 13 参数形态的 `QuotaService.UsageCommand`（L77-L78）。

## 依赖与契约

`@SpringBootTest` + `@AutoConfigureMockMvc` + `@Testcontainers`（L27-L29，虽未直接用 MockMvc）；`MySQLContainer("mysql:8.4.13")`（L43）；`@DynamicPropertySource`（L45-L51）注入 datasource 三键与 `btxt.uploads.dir`。直插表名与列名（`wlt_token_entries`、`txn_id/account_code/direction/amount_credits`）构成对数据库 schema 的硬契约，Flyway 建表变更即碎。`run("test")` 的入参为对账批次标识。

## 风险与边界

- 直写 SQL 依赖列名与可空性（`txn_id=0` 是否唯一键冲突未在源码中断言），schema 演进会静默破坏。
- 只断言 `status` 与 `diffJson` 中的 `"ok":false`，未校验差异条目内容（哪张表、差多少）。
- 未覆盖对账写入自身记录（`latestStatus` 之外的批次历史）、并发对账或失败重试。
- 未断言修复开关/修复接口不存在，仅凭"调用后余额不变"推出不自动修复。
- 结算金额 4 依赖默认定价种子（1/2/2 每千 token），改种子会连带改余额断言。
