# platform/foundation-flashsale/pom.xml

- sha256: 9e47755939be90279e2bc813491ca58a3c7eb7058ff742990134d8dda9861f74
- category: config
- loc: 44
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

秒杀域模块 POM：依赖 common、catalog、order 与 micrometer-core，承载活动、配额分配、用户限额与状态轮转等能力的编译单元。

## 关键实现

- 内部依赖（L14-L28）：`foundation-common`、`foundation-catalog`（L19-L23，读取商品）、`foundation-order`（L24-L28，创建秒杀订单）。
- 指标（L29-L32）：`io.micrometer:micrometer-core`，版本由 Boot BOM 管理。
- 持久层（L33-L37）：mybatis-spring-boot-starter 4.1.0。
- 测试（L38-L42）：spring-boot-starter-test（test）。
- 无明显 web 依赖：对外接口由 app-core 暴露，模块内只有调度任务（`btxt.flashsale.poll-ms`、`btxt.outbox.poll-ms`）。

## 依赖与契约

依赖方向 flashsale → {catalog, order, common}；app-core 依赖本模块。配套 schema 为 `V8__flashsale.sql`：`fs_activities` 的 `quota`/`sold`/`per_user_limit`（L6-L8）与 `version`（L12）构成乐观锁扣减契约，`fs_allocations` 的 `uk_fs_allocations_order (order_id)`（L26）保证一单一分配，`fs_user_quotas` 以 `(activity_id, user_id)` 为主键（L35）记录用户额度消耗。

## 风险与边界

- 秒杀库存以 `sold` 累加 + 乐观锁 version 实现，无数据库级 `sold <= quota` 约束，超卖防线完全在应用事务内。
- `discount_bp` 以基点（万分比）整数存储，折扣上限与四舍五入规则不在 schema 中固化。
- 活动状态 ENUM('DRAFT','SCHEDULED','ACTIVE','ENDED') 与调度轮转绑定，新增状态需 ALTER；未发现其他显式风险。
