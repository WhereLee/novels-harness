# platform/foundation-quota/pom.xml

- sha256: 608a54e9aba2570d26d30b3eaca094f0a8786a61f1b2ce763c473f534e9d3aaa
- category: config
- loc: 39
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

配额域模块 POM：依赖 foundation-common 与 foundation-wallet，引入 micrometer-core，承载 LLM 用量计价、预占/结算/过期释放等能力的编译单元。

## 关键实现

- 内部依赖（L14-L23）：`foundation-common` 与 `foundation-wallet`（L19-L23）；预占本质是对钱包积分做冻结/扣减。
- 指标（L24-L27）：`io.micrometer:micrometer-core`，版本由 Boot BOM 管理。
- 持久层（L28-L32）：mybatis-spring-boot-starter 4.1.0。
- 测试（L33-L37）：spring-boot-starter-test（test）。
- 无 build 段与 web 依赖；调度参数 `btxt.quota.*` 由 app-core 配置注入。

## 依赖与契约

依赖方向 quota → wallet → common；下游为 app-core 与 contract。配套 schema 为 `V7__quota.sql`：`qt_pricing_rules` 的价格单位是「每千 token 的 credits」（`input/output/reasoning/cached_credits_per_k`，L5-L8），并在 L14-L18 播种 `default/default` 规则（1/2/2/0，生效时间 2026-01-01）；`qt_reservations` 状态 ENUM('RESERVED','SETTLED','RELEASED','EXPIRED')（L30）与 `uk_qt_reservations_idem (idempotency_key)`（L38）构成预占幂等契约；`qt_usages` 以 `uk_qt_usages_idem`（L59）保证上报幂等。

## 风险与边界

- 计价规则按 provider+model 查询但无唯一约束，同一 provider/model 可插入多条重叠生效区间，取哪一条由应用 SQL 决定，schema 不保证。
- 播种行使用固定日期字面量，时区语义取决于会话时区（compose 设 TZ=Asia/Shanghai）。
- 预占过期依赖轮询（`btxt.quota.expiry-poll-ms`）而非数据库 TTL，进程停摆期间过期不会结算；未发现其他显式风险。
