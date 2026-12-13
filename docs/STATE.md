# V2 基座 STATE

> 协议见 `docs/开发1044.md` §15。本文件是跨会话唯一进度源；压缩或中断后从这里恢复。

## 当前阶段

基座线完成并已合入 main（`590820c`，origin 与 ecs 双远端）；Python 工程化治理同批入库。仅剩垂直线的 Python C1–C3（归垂直线实现）与产品参数拍板。

## 已完成（2026-12-13）

- P0 环境：服务器扫描；专用 SSH 公钥（未改密码）；2G swap + `vm.swappiness=10`；Docker 日志轮转 50m×3。同步通道：bare 仓库 `/srv/git/btxt-v2.git` + 工作副本 `/root/workspace/btxt-v2`（main@10ca37c）。
- 镜像就绪：temurin 21-jdk、maven 3.9-temurin-21、mysql:8.4.13（1.1GB）、redis:8.12.2（259MB）、apache/kafka:4.4.0（705MB）。
- worktree：`C:/Users/lrs/Desktop/btxt/v2-foundation`，分支 `feat/foundation`，基于 `main@10ca37c`。
- P1 冻结：`docs/RESEARCH_foundation_20261213.md`；9 个 Maven 坐标核验 9/9 HTTP 200；Boot 4.2.0 + MyBatis 4.1.0 + springdoc 3.3.0 运行时实证通过（启动 8.86s，`/v3/api-docs` 200，`SqlSessionFactory` 非空）。
- P2 冻结：两轮独立评审 + 聚焦复审 zero_blocking；架构覆盖进程/模块/ER/状态机/复式账本+lot/抢购/额度/契约 C0–C5/安全/可观测/部署/CI；1044 §5 传输基线改为 WS mux 并登记三项 Python 契约扩展。
- 评审处置：A1–A15、B1–B9 全部修入正文并记录于架构 §16。
- P3 完成：12 reactor（聚合器 + 11 子模块）构建；HMAC 4/4、ArchUnit 4/4、Testcontainers MySQL 1/1；compose 基座（MySQL/Redis/Kafka）健康。证据 `docs/evidence/2026-12-13-p3-scaffold.md`。代码在 `C:/Users/lrs/Desktop/btxt/v2-foundation/platform`（未提交）。

## P4 进度

- account：完成。证据 `docs/evidence/2026-12-13-p4-account.md`。认证端点、JWT、刷新令牌轮换/重放、管理员引导、统一错误体。
- catalog：完成。证据 `docs/evidence/2026-12-13-p4-catalog.md`。上传落盘/同内容去重/归属隔离/空文件 400/商品只读/管理员 403、会话归属登记。
- wallet/order/payment：完成。证据 `docs/evidence/2026-12-13-p4-purchase.md`。复式账本 + credit lots、订单状态机、虚拟支付、退款按 lot、outbox 履约。
- quota/flashsale：完成。证据 `docs/evidence/2026-12-13-p4-quota-flashsale.md`。预留/结算/释放/过期、迟到用量只记不扣、后付接口、抢购条件扣减/限购/关单释放。
- P5 内部契约：完成 Java 侧。证据 `docs/evidence/2026-12-13-p5-internal.md`。HMAC 过滤器（±300s、nonce 去重、原样 query）、`/internal/quota/*`、`/internal/session-owners/*`、Python 导入客户端 wire 测试。
- P6 硬化：完成基础项。证据 `docs/evidence/2026-12-13-p6-hardening.md`。200 请求（32 线程池）抢 5 名额无超卖、对账七项不变量与差异检测（不改账）、审计落库、业务指标、backup/restore/replay_outbox 脚本、网关 JWT/代理/C5/上传封禁（WS mux 由合并 gate 补齐）；compose apps 冒烟通过（网关注册→上传→列表→401/502）。
- Python 治理：完成基线。证据 `docs/evidence/2026-12-13-python-governance.md`。组合根 + 配置对象 + 依赖图审计（冻结 4 个存量循环、禁止新增）；843 passed / 4 skipped、ruff 全绿；V1 gate checks 全 passed（工作树 dirty，干净树需重跑）。
- 跨语言 C0：完成。证据 `docs/evidence/2026-12-13-p7-cross-language.md`。Java↔Python 向量一致；真实 Python 进程接受 Java 签名、拒绝篡改/过期；CI 增加 cross-language job。
- 合并 gate（Java 侧）：完成。证据 `docs/evidence/2026-12-13-merge-gate-mux-ownership.md`。WS mux ticket/首帧校验/逐帧透传/30 分钟上限；会话归属登记-校验-删除联动；compose uploads 卷；含真实订单/支付/退款流水的备份→临时 MySQL 恢复演练；独立审查处置（旧 `/api/sessions` 越权、Idempotency-Key 透传、mux 上下文签名、请求体限流、关闭竞态）；聚焦复审补网关 HTTP 转发 C0 签名（含回填 GET 与 cleanup DELETE），第三轮复核处置签名路径规范化、IT stub 验签缺口与实测脚本加严，并经网关→真实 Python 进程实测（未签名 401；经网关 GET/编码路径 404、POST/DELETE 405 无鉴权失败、`/api/health` 200；`LIVE_C0_OK`）；全量 verify 复跑 core 9/9、gateway 5、contract 10（9+1 skip）；compose 重建后冒烟与经网关下单复跑通过（book id=7、`PENDING_PAYMENT`）。
- 仓库合并收尾：`feat/foundation`（`46036e1`/`668d662`/`20a9d5a`，新增 158 文件）与 `chore/v2-governance`（`1a74c78`/`779d91d`/`c5c6ffe`）按 1044 §4 顺序合入 main（`5a4723f`、`590820c`），origin 与 ecs 均已推送。CI 首跑发现非 root runner 下 `fileStorage` 默认 `/data` 不可写（服务器 root 构建掩盖），IT 已按既有模式覆盖 `btxt.uploads.dir` 后 `foundation`/`checks` 全绿（含 cross-language）。合并后：main `checks` 通过；本地 main 树 V1 gate 全绿；服务器从 bare 干净检出 main@`590820c` 后 `mvn verify` BUILD SUCCESS。
- 合并后自检：独立只读子代理 8 项核验结论 zero_blocking（Git 三端一致、CI 绿、本地门禁复跑 8 项 passed、文档 SHA/证据一致、代码存在性、垂直线边界、安全卫生）；5 项 minor 已处置（719→新增 158 口径、阻断措辞改为垂直线合入/生产发布、补记 `668d662` checks 偶发失败 run 49101801355、服务器 origin/main 跟踪同步、compose-smoke 增加 502 断言并实测通过 book id=8）。证据同上。

## 下一步

- 垂直线（用户主导）：C1 用量上报、C2 `X-Btxt-Context` 校验与列表过滤、C3 导入端点；基座侧已备 stub 契约与阻断规则（DECISIONS V2-D06）。
- 产品参数拍板后落配置（定价/token 包、抢购、退款/超时、限流、`quota.reserve_estimate`、Kafka 保留期、合并后部署目标）。
- 部署：如需把服务器 compose 栈更新到合并后 main，按 1044 §12 走 SSH 隧道与按需端口，不新开访问面。

## 开放决策（产品参数）

- 定价与 token 包；抢购折扣/名额/时间窗；退款窗口与规则；订单超时；限流阈值；`quota.reserve_estimate`；Kafka 保留期；合并后部署目标。

## 证据

- `docs/evidence/2026-12-13-merge-gate-mux-ownership.md`
- `docs/evidence/2026-12-13-env-scan.md`
- `docs/RESEARCH_foundation_20261213.md`
- `docs/ARCHITECTURE_foundation.md`（冻结 SHA 见 DECISIONS V2-D05）
- 版本实证日志：服务器 `/root/workspace/version-probe/`
