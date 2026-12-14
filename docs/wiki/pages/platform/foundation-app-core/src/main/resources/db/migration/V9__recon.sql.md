# platform/foundation-app-core/src/main/resources/db/migration/V9__recon.sql

- sha256: 4b91735bbeaef4388d0943bc05746d394addaf03c370035173a1825e0d65d0ec
- category: config
- loc: 8
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

对账域 Flyway 迁移：建单表 `recon_reports`，持久化每次对账运行的结论（无差异/不一致）与差异明细。

## 关键实现

- 结构（L1-L8）：自增主键 `id`；`run_at DATETIME(3) NOT NULL`（L3 运行时刻）；`scope VARCHAR(32) NOT NULL`（L4 对账范围标记）；`diff_json VARCHAR(4000) NOT NULL`（L5 差异明细，非空即“空差异也写 `{}` 之类的字面量”）；`status ENUM('OK','MISMATCH')`（L6）；`created_at DATETIME(3) NOT NULL`。
- 无索引、无唯一键：同一 `run_at`/`scope` 可重复写入，保留全部历史。
- 无外键：对账对象（订单/支付/批次）仅以 `diff_json` 内容表达。

## 依赖与契约

写入方为 `ReconService`，其调度 cron 由 `btxt.recon.cron` 提供（application.yml L77-L78，默认 `0 0 2 * * *`，即每日 2 点）。恢复演练流程要求「恢复后必须跑对账/不变量校验才算通过」（restore.sh L3 与 L30 注释），对账结果即落在本表。`status='MISMATCH'` 是运维告警的事实来源。

## 风险与边界

- `diff_json` 上限 4000 字符，差异项较多时写入会失败或需应用侧截断（截断逻辑不在本文件）。
- `scope` 为自由文本，拼写差异会拆散同一对账口径的历史；schema 不约束。
- 无索引，按 scope/时间检索会全表扫描，历史量大后查询变慢；未发现其他显式风险。
