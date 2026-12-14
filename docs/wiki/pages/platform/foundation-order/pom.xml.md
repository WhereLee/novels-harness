# platform/foundation-order/pom.xml

- sha256: db549c06461b2aa84e67b978bcab220695ceeeddca1abbd1e7feb8629a1102ac
- category: config
- loc: 35
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单域模块 POM：依赖 foundation-common 与 foundation-catalog，承载下单、超时关单等能力的编译单元，是 payment 与 flashsale 的上游。

## 关键实现

- 内部依赖（L14-L23）：`foundation-common`（L14-L18）与 `foundation-catalog`（L19-L23），均 `${project.version}`；订单需要读取商品信息，故显式依赖 catalog。
- 持久层（L24-L28）：mybatis-spring-boot-starter 4.1.0。
- 测试（L29-L33）：spring-boot-starter-test（test）。
- 无 micrometer、无 redis：订单域的指标与延时任务只依赖 Spring 调度（`OrderTimeoutJob` 读取 `btxt.order.timeout-minutes` 与 `btxt.order.timeout-poll-ms`）。

## 依赖与契约

依赖方向 order → catalog → common；下游 payment（pom L19-L23）与 flashsale（pom L24-L28）依赖本模块。配套 schema 为 `V4__order.sql`：`ord_orders` 状态机 ENUM('CREATED','PENDING_PAYMENT','PAID','FULFILLED','REFUNDED','CLOSED')（L9），`uk_ord_orders_idem (user_id, idempotency_key)`（L18）为幂等契约，`idx_ord_orders_timeout (status, created_at)`（L20）是超时关单扫描索引。

## 风险与边界

- 订单状态以 MySQL ENUM 固化，新增状态必须 ALTER TABLE，且与 wallet/payment 的状态判定需同步发布，属不可逆 DDL 点（ENUM 值删除会截断数据）。
- 幂等的粒度是「用户 + idempotency_key」，同一用户跨场景复用同一 key 会被误判为重复单。
- 未引入 micrometer，订单指标需由 app-core 或下游上报；未发现其他显式风险。
