# platform/foundation-payment/pom.xml

- sha256: 1c35fab61d529cf40c6e49a5d21cb6f15f377dfc39fff7093fd4cec8a6a3d566
- category: config
- loc: 44
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付域模块 POM：依赖 common、order、wallet 三个内部模块，并引入 micrometer-core 用于支付链路指标，承载支付单、退款、回调与履约发放在内的编译单元。

## 关键实现

- 内部依赖（L14-L28）：`foundation-common`、`foundation-order`（L19-L23）、`foundation-wallet`（L24-L28）；支付成功要改订单状态并发放积分批次，故同时依赖二者。
- 指标（L29-L32）：`io.micrometer:micrometer-core`（无版本，Boot BOM 管理）；仅在库内使用计量 API，注册表由 app-core 的 prometheus registry 提供。
- 持久层（L33-L37）：mybatis-spring-boot-starter 4.1.0。
- 测试（L38-L42）：spring-boot-starter-test（test）。
- 无 build 段、无 web 依赖。

## 依赖与契约

依赖方向 payment → {order, wallet, common}；下游仅 app-core 与 contract。配套 schema 为 `V5__payment.sql`：`pay_payments` 的 `channel ENUM('MOCK')`（L7）当前只支持模拟通道，`uk_pay_payments_idem (user_id, idempotency_key)`（L18）与 `uk_pay_refunds_idem`（L37）为幂等契约，`pay_callbacks` 的 `uk_pay_callbacks_replay (external_txn_id, payload_sha256)`（L50）是回调重放去重键。退款窗口由 `btxt.payment.refund-window-hours` 控制。

## 风险与边界

- channel 只有 MOCK 一个 ENUM 值，接入真实渠道需 ALTER TABLE 扩展 ENUM，属不可逆 DDL 点。
- `uk_pay_refunds_payment (payment_id)`（L38）表示一笔支付最多一条退款记录，部分退款/多次退款需要改约束。
- micrometer-core 无注册表实现，独立运行时指标为空；未发现其他显式风险。
