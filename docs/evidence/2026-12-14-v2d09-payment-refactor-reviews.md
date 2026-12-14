# 证据：V2-D09 支付/额度语义重构三轮独立审查 — 2026-12-14

- 范围：`docs/DECISIONS.md` V2-D09 的实现（V11 迁移 + wallet/quota/payment/order/flashsale/app-core 共 16 文件改动 + RefundPricingFlowIT 新增 12 用例 + QuotaFlashSaleFlowIT/ReconFlowIT 适配）。
- 流程：实现子代理 → Round A（规格覆盖）→ Round B（实现对抗）→ 编排者修复 → Round D（修复复验）。Round A/B/D 均为独立只读子代理，全程未自审自签。

## 本地实测

- 全量单测 `mvn -B -ntp test`：common 19 + core 49 + gateway 60 + contract 10（1 skip=PythonLiveContractTest 环境门控）= **138 通过 / 0 失败**。
- 本地 MySQL 行为变体（Testcontainers 本机无 Docker 的等价跑法，临时脚手架验证后已删除）：RefundPricingFlowCheck 9/0/0/0、本地变体 2 类 3/0/0/0，合计 **12/12**。
- `mvn -pl foundation-app-core -am test-compile`：BUILD SUCCESS（修复后含新测试）。

## Round A（规格覆盖）：20/21 OK，1 偏差已修

- 依 V2-D09 推导 21 条行为清单，逐条裁决（行为级证据：调用链/SQL/断言，如 QuotaService.java:146-156 冻结+overage 双段、IT:151-161 幂等重放）。
- DEVIATE 6-1（fulfillment skip 缺审计）→ 已修：FulfillmentService 注入 AuditService，skip 落 `FULFILLMENT_SKIPPED` 审计（与 markPublished 同事务），IT 补 `audits.countByAction` 断言。
- 非阻断残余 3 条：①两个计数器无专门断言（行为已由余额断言证明）；②迟到补扣不足分支无专项测试（chargeAvailable 不足路径由 1-4 用例覆盖）；③V2-D09 文本中 reserve-min 歧义 → 已修正决策文本（无下限钳制，避免过度冻结）。

## Round B（实现对抗）：3 blocker（均附手算反例），已修

- **B1** 非整除单价下 claw 下取整跨多次部分退款漏钱（1000 分/3 credits 反例：二退 claw=0 白得 1 credit）→ claw 改进位，可证 `amount≤⌊R·C/T⌋ ⇒ ⌈amount·T/C⌉≤R`。
- **B2** 不同 Idempotency-Key 并发退款读旧 sum 可超退 → `pay_payments` 行 `FOR UPDATE`（PaymentMapper.lockById）串行化 + `addRefunded` SQL 余量守卫 + WalletService 检查受影响行数。
- **B3** 部分退款未退清的 PAID 单遇迟到 paid 事件发放全量 credits → FulfillmentService 改认领式交付：退款已发生（sumSucceededByOrder>0）→ skip(REFUND_STARTED)；`markFulfilled` 条件更新作认领，失败 → skip(CLAIM_LOST)；认领成功才发放。

## Round D（修复复验）：zero_blocking

- B1/B2/B3 全 CLOSED（反例数值推演与修复后行为一致：rf5=666/2/REFUNDED、rf6 二退被 allowedMax=333 拒、rf7 skip+审计+事件发布）。
- 新问题扫描：锁序无环（全库仅退款持 pay_payments 行锁）；audit/markPublished 同事务无重复；无手工构造受影响类；旧 API 无残留调用。
- **登记残余 N1（进 G1）**：履约先提交 × 退款事务陈旧快照 → 无 claw 全额退款（窗口 2s 轮询级，上限单笔订单全额）。历史窗口（旧代码同窗亦漏）；修法：履约同样 lockById(payment) + 退款在锁后对订单行做锁定读再定 wasFulfilled/lot。

## CI 实跑（提交 be286ba，2026-12-14）

- foundation 49311650719 / checks / docs-gates 三 workflow **全绿**。
- `mvn verify`（Testcontainers 真实 MySQL）：`RefundPricingFlowIT` **12/0/0/0**（含 Round B 三个反例：非整除价格部分退款、不同 Key 并发退款、部分退款后迟到 paid 事件）、`InternalContractIT` 旧契约 1/0/0/0（HMAC/重放/过期拒绝不变）、`QuotaFlashSaleFlowIT` 2/0/0/0、全模块单测 49+19+60+10=138/0。
- 过程中修复两个提交级问题：①rf7 测试未隔离 payments.pay 自动入队的 paid 事件（计数 +2，a9a57b9 修）；②Jackson 3 对 record 缺省 primitive 传 null 默认拒映射 → `/internal/quota/reservations` 可选字段改包装类型（be286ba 修，InternalContractIT 回归通过即验证）。
