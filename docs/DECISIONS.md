# V2 DECISIONS（ADR）

> 与 V1 开发文档中的 D-xx 编号不混用；V2 条目使用 V2-D 前缀。仅记录已采纳决策与理由。

## V2-D01 开发执行模型：本地编辑 + 服务器构建/测试/运行

日期：2026-12-13。状态：采纳。

本地 QoderCN 负责编辑、决策与审查编排；服务器仅承担构建、测试、容器运行与部署。同步走服务器 bare 仓库 `/srv/git/btxt-v2.git`（本地 remote `ecs`），不在 SSH 会话里做文件编辑。理由：文件工具只作用于本地工作区；服务器承担重型执行，且可被 CI 复用同一批脚本。

## V2-D02 凭据与访问方式

日期：2026-12-13。状态：采纳。

使用专用 ed25519 公钥以 root 登录；不改密码、不禁密码。密码只用于首次安装公钥，之后不再使用。不引入 UFW 规则变更；安全组当前仅 22，80/443 等按需再开。理由：最小改动、可回退、不扩大攻击面。

## V2-D03 环境基线

日期：2026-12-13。状态：采纳。

2G swap + `vm.swappiness=10`；Docker 日志轮转 `50m × 3`；保留服务器既有 registry mirrors（直连 Docker Hub 已验证可用）。理由：8G 内存与 40G 系统盘下的构建/容器稳定性。

## V2-D05 P2 架构冻结

日期：2026-12-13。状态：生效。

`docs/ARCHITECTURE_foundation.md` 经 Round A（规格）、Round B（对抗）与聚焦复审，zero_blocking 冻结。

SHA-256：`9ac7c0bc16a23eee3e1a343aad5229a58cd8b74941aadda20db1a8038828b8e8`

变更规则：实现偏离或契约变更须新增 ADR 条目；文档修改产生新 SHA 并记为修订版，旧 SHA 保留。

## V2-D04 技术栈与版本冻结

日期：2026-12-13。状态：采纳（P1 已冻结）。

详见 `docs/RESEARCH_foundation_20261213.md`。冻结：Java 21；Spring Boot 4.2.0（Framework 7.1.0 / Security 7.2.0）；Maven 3.9.x；MyBatis starter 4.1.0；Flyway 12.11.0（`starter-flyway`）；`mysql-connector-j` 26.10.0；镜像 `mysql:8.4.13`、`redis:8.12.2`、`apache/kafka:4.4.0`（KRaft）；ShedLock 7.12.0；springdoc 3.3.0；Testcontainers 2.0.5（`testcontainers-mysql` / `testcontainers-kafka` / `testcontainers-junit-jupiter`，Redis 用 `com.redis:testcontainers-redis:2.2.4`）；JWT 用 `starter-security-oauth2-resource-server` + Nimbus HS256；`maven-compiler-plugin` 3.16.0；Actions checkout@v7 / setup-java@v5 / setup-python@v6 / upload-artifact@v7（2026-12-13 修订，见下）。

坐标迁移：Web 用 `starter-webmvc`；Flyway/Liquibase 用专用 starter；Jackson 3 为主。组合实证（2026-12-13）：最小应用（webmvc + oauth2-resource-server + MyBatis 4.1.0 + springdoc 3.3.0 + H2）启动 8.86s，`/v3/api-docs` 200，`SqlSessionFactory` 装配成功；MySQL Testcontainers 组合留 P3 复核。镜像 `mysql:8.4.13`（1.1GB）、`redis:8.12.2`（259MB）、`apache/kafka:4.4.0`（705MB）已预拉。形态维持：模块化单体，七业务模块 + 共享基础设施，最多两个进程（commerce-core、quota-gateway）。

修订（2026-12-13）：CI Actions 版本按公开证据更正——`actions/setup-java` 由 v6 改为 v5（截至 2026-10 官方 release 与迁移提示均为 v5，v6 无公开证据）；`actions/upload-artifact` 采用 v7（Node 24 时代主版本，2026-08 起多个仓库在用；原 v4 已过时）。`actions/checkout@v7` 与 `actions/setup-python@v6` 保留（均有 release/使用证据）。V1 存量 `checks.yml` 不动（runner 以 Node 24 强制运行旧主版本，仅告警），以守住 V1 行为。

## V2-D06 网关交付范围与合并 gate（P5/P6 实施口径）

日期：2026-12-13。状态：采纳。

P5/P6 已交付：quota-gateway 进程的 JWT 校验、`/api/auth/**` 与 `/commerce/**` 到 commerce-core 的 HTTP 代理、`/api/**` 到 python-ai 的代理与 `X-Btxt-Context` HMAC 注入、Python 上传入口封禁（410 `USE_COMMERCE_UPLOAD`）、C5 统一错误体与 request_id、404/500/超时映射；wire 级 `GatewayProxyIT` 覆盖。

明确未交付并作为合并/部署 gate：
1. ~~WS mux（`/api/remote.mux`）隧道与 30 分钟上限、首帧 `open` 归属校验——当前返回 501 `UNAVAILABLE`。~~ 已完成（2026-12-13，`docs/evidence/2026-12-13-merge-gate-mux-ownership.md`）。
2. ~~网关在会话创建/删除时调用 core 登记/移除 `cat_session_owners`，以及 `/api/harness/sessions/**`、`/api/books/**` 的网关切前归属查询。~~ 已完成（同上）。
3. Python 垂直侧 C1 用量上报、C2 `X-Btxt-Context` 校验与列表过滤、C3 导入端点。
4. ~~compose `apps` 真实冒烟与备份恢复演练。~~ 已完成（冒烟 + 临时 MySQL 恢复演练，同上）。

门禁：第 3 项完成前不得宣称生产就绪或执行生产发布；阻断对象为垂直线合入与上线（基座线 P7 已于 2026-12-13 合入 main），foundation 侧单元/集成/契约门禁保持全绿。

补充（2026-12-13）：存量会话回填使用 `platform/scripts/backfill_session_owners.py`（前置：书已通过 C3 导入 core 并归属 `BTXT_ADMIN_USER_ID`）；网关生产 profile 下内部密钥缺失即启动失败。

## V2-D07 容器资源上限修订（覆盖冻结架构 §12 资源列）

日期：2026-12-14。状态：生效。

**冲突**：冻结架构 `docs/ARCHITECTURE_foundation.md` §12（行 248-254）资源列（mysql 1.5G / redis 256M / kafka 1G / core 1G / gateway 512M / python-ai 1.5G / prometheus 512M，合计约 6.3G）与计划 v2.4 决策 6 的实配（6080MiB）不一致；G0-B 预算表与 compose 按后者落地，审计 A-B1 要求以 ADR 显式修订。

**决定**：资源上限以 `docs/PLAN_5Y_UPGRADE_20261213.md` §5 决策 6 与 `docs/RESOURCE_BUDGET_20261213.md` §3 为唯一运行口径，覆盖架构 §12 资源列：

| 服务 | 架构 §12 旧值 | 现行值（MiB） |
|---|---|---|
| mysql | 1.5G | 1280 |
| redis | 256M | 192 |
| kafka | 1G（堆 512M） | 1152（堆仍 `-Xmx512m`） |
| commerce-core | 1G | 896 |
| quota-gateway | 512M | 640 |
| python-ai | 1.5G | 768（planned） |
| prometheus | 512M | 320（planned） |
| rabbitmq | 未列 | 256（planned） |
| grafana | 未列 | 192（planned） |
| jaeger | 未列 | 320（planned） |
| node-exporter | 未列 | 64（planned） |

合计 6080MiB≈5.94GiB；加 OS≤1G ≤7.0G < 宿主 7.35GiB；6144MiB 为含 OS 余度的上限口径。`MaxRAMPercentage=60`、`ExitOnOutOfMemoryError`、Kafka 堆 512M 不变。

**理由**：固定 4C8G 下按 v2.4 实际组合统一预算，避免架构表、预算表、compose 三处漂移；E14 锚点即以 6080MiB 计量。任何数字变更须先改预算表并过 `scripts/resource_budget_check.py`，再改 compose。

**SHA 处置**：本次不修改冻结架构正文，V2-D05 的 SHA 保持 `9ac7c0bc…`；本 ADR 是 §12 资源列的唯一修订记录。架构正文若随 H1 重冻结，再按 V2-D05 生成新 SHA 并保留旧值。

**回链**：`docs/RESOURCE_BUDGET_20261213.md` §1/§3；`platform/docker-compose.yml`；`docs/ops/RUNBOOK_20261213.md` 资源/部署段。

## V2-D08 G0 分支保护豁免（用户决定）

日期：2026-12-14。状态：采纳（用户批准）。

用户明确决定不添加 GitHub `main` 分支保护（原话“那就不加”；理由：单人项目，不愿为仓库设置停住 G0，接受无保护风险）。影响：E08 的“分支保护”子项不闭合，E08 记为“部分（用户批准残余）”；`main` 仍允许直接 push/merge、force push 与删除。其余 G0 门禁（CI 分阶段、SBOM/SAST/secret scan、docs-gates、首跑全绿）保持有效。

该豁免仅限当前单人开发阶段；未来引入协作者、自动化推送或部署流水线时须重新评估。G0 闭合记录见 `docs/evidence/2026-12-14-g0-closure.md`。


## V2-D09 支付与额度语义修订（部分退款 / 软预付 / 按模型定价）

日期：2026-12-14。状态：采纳（用户授权："第一大块都由你决定，需要看官网文档、在线调研相关项目的标准做法做理性分析，可以重构"）。

**调研依据**：DeepSeek（本项目的计费参照）为纯预付：余额归零即对**新请求**返回 402 拒绝、不产生欠费，退款原则上不支持；OpenAI 预付费说明明确"积分用完后 API 访问未必立即停止，在途用量可令余额短暂为负，超出部分从下次购买中扣除"；Perplexity 帮助中心同样声明"积分耗尽时已在执行的任务仍会被计费，余额可低于零"。社区总结的通行模式即"软预付费：请求开始前校验有余额，一旦授权就按实际用量记账，允许有界透支，余额为负后阻止下一次调用"（单请求未结算金额、单用户负余额、并发数都要有边界）。

**决定**（全部为运行口径，落地于 V11 迁移与支付/额度/钱包服务重构）：

1. **软预付结算**：保留"可用余额为 0 时拒绝新回合预留"（对齐 DeepSeek 402 硬停）；在途回合按**实际用量全额计费**——预扣冻结部分照旧结算，超出预留部分（overage）从可用余额继续扣（`chargeAvailable`，幂等键 `overage:<reservationNo>`）；可用余额不足以覆盖 overage 时，扣到 0 为止、差额记 `unbilled_credits` 并打点 `quota_unbilled_total`/`quota_overage_charged_total`（不再无限漏收）。迟到用量（预留已过期/已结算后到达）同口径：先尽力补扣（幂等键 `late:<reservationNo>`），不足部分才落 `late_unbilled`。不改复式账本平衡与 lot 覆盖不变量，不引入负余额（本系统规模下，为分位级差额引入债务账本不划算）。
2. **按模型定价**：`qt_pricing_rules` 起用 `(provider, model)` 维度 + `effective_from<=now` 时间条件（修复"未来生效规则被选中计价"），加唯一键 `(provider, model, effective_from)`；`/internal/quota/usages` 契约增加 `provider`、`model` 两个可选字段，先精确匹配再回退 `('default','default')`。种子价目：flash 系 (1,2,2,0)、pro 系 (4,8,8,0) credits/千 token，`effective_from=2026-01-01`，价格在库可调。
3. **预留估算精确化**：`/internal/quota/reservations` 契约增加可选 `provider`、`model`、`prompt_tokens`、`max_output_tokens`；Java 按生效价目估算预扣 = ceil((prompt×in + max_out×(out+reasoning))/1000)，钳位 ≤`btxt.quota.reserve-max`（默认 2000；无下限钳制，小额估算允许，避免过度冻结余额）；旧客户端只传 `estimate_credits` 时行为不变（仅受 reserve-max 钳制）。Python 侧用量上报/预留调用尚未实现（anchors F10b），**H4 实现时必须按本契约**。
4. **部分退款**：退款对象从"整单"改为"未消耗部分"——可退金额 = 该订单 lot 的未消耗且未退 credits × 单 credit 实付单价（= 订单实付金额 / 发放 credits，秒杀单用实付快照价，见第 5 条）；`pay_refunds` 去掉 `uk_pay_refunds_payment` 唯一约束改普通索引（一支付可多次退款，直至累计可退金额为 0）；`wlt_credit_lots` 增加 `refunded_credits` 列（lot 剩余 = granted − consumed − refunded，全部退完才置 REFUNDED）；已消耗部分不可退（对齐 DeepSeek"已用不退"）。订单状态机不变：仅当退款累计金额 = 支付金额时才 `markRefunded`，部分退款期间订单保持原状态。退款窗口 `windowHours` 启动期校验 ≥1（默认 168h 不变）。
5. **秒杀价格与限额快照**：订单明细快照记录**实付单价**（amount/quantity，修复秒杀单记原价的对账缺口）；`fs_user_quotas` 增加 `limit_snapshot`（下单时定格 `per_user_limit`，含回填），限购判断以快照为准，改活动限额不改写历史用户语义。
6. **order.paid 事件对非 PAID 订单**：显式跳过（warn + `fulfillment_skipped_total` + 审计），`markPublished` 不重试——订单已 REFUNDED 等终态时重投无意义，但必须可观测，不得静默。

**回链**：`platform/foundation-app-core/src/main/resources/db/migration/V11__refund_pricing.sql`；wallet/quota/payment/order/flashsale 服务与 `InternalQuotaController`；stub 契约测试同步更新。

## V2-D10 资源与备份再基线（4C8G 内求稳定小占用）

日期：2026-12-14。状态：采纳（用户指示：施展范围只有 4C8G/40G 单机；生产级摆设无用——如备份"有思想就可以了"，不要 7 天/14 天存储浪费；目标是稳定前提下资源占用尽可能小，而不是按满 4C8G 设计）。

**依据**：`grep -rln kafka platform/foundation-*/src/main` 为空——Kafka 在全部主代码中零引用（无生产者/消费者/配置），compose 中却常驻运行并占 1152MiB 限额（实际 RSS 约 600-700MB），`commerce-core.depends_on` 还要求它 healthy 才能启动；Kafka 官方/社区实践最小堆 256m、推荐 512m 起步（低于 256m 频繁 Full GC），对一个零消息量的单机纯开销。MySQL 8.4 默认 `innodb_buffer_pool_size=128M`，实际 RSS 约 400-500MB，1280MiB 上限过松。

**决定**：

1. **Kafka 降为 compose profile `mq`（默认不启动）**：`kafka` 服务加 `profiles: ["mq"]`，启用方式 `--profile mq`；`commerce-core` 去掉对 kafka 的 `depends_on`（readiness 门控只留 MySQL/Redis，与 G0-C2 探针口径一致）；`compose-infra-check.sh` 默认校验 mysql+redis，`BTXT_INFRA_SERVICES` 可覆盖。事件链路（outbox→recon）本就基于 DB 轮询，不依赖 Kafka；未来真有消费者时一条命令拉起。
2. **mysql 限额 1280→768 MiB**：默认 buffer pool 128M，RSS ≈ 设置值×1.1 + 连接开销；768MiB 上限足够覆盖 mysqldump/迁移并防失控。core 896m（网关体 85MB 缓冲需要余量）、gateway 640m、redis 192m 维持。
3. **运行口径目标**：默认常驻上限合计 2496MiB（mysql 768 + redis 192 + core 896 + gateway 640），宿主余量最大化；预算表把 kafka 标注"profile mq（默认不启动）"，`resource_budget_check.py` 对 kafka 按 planned 规则处理（出现才校验 1152m/堆 512m）。
4. **备份最小化（保留思想，去掉冗余存储）**：服务器常驻**仅 1 份**备份（新备份成功后删除旧份）；废除 `-mtime +7` 滚动删除；删除动作限定时间戳目录名模式（`[0-9]{8}-[0-9]{6}`）防 BTXT_BACKUP_DIR 指错误删；mysqldump 口令改走 `--defaults-extra-file`（进程表不可见）；本地周拉与月度恢复演练保留（RPO 思想不变）。迁移前仍先临时备份。
5. 数字变更遵循 V2-D07 协议：先改预算表 → 过 `scripts/resource_budget_check.py` → 再改 compose。冻结架构正文不改，SHA `9ac7c0bc…` 保持，本 ADR 与 V2-D07 共同构成 §12 资源列修订链。

**回链**：`platform/docker-compose.yml`；`platform/scripts/compose-infra-check.sh`、`backup.sh`；`docs/RESOURCE_BUDGET_20261213.md` §3/§5；`docs/ops/RUNBOOK_20261213.md` §2/§5/§6；`scripts/resource_budget_check.py`。

## V2-D11 无真实支付通道 / 产品参数后置 / 单实例声明

日期：2026-12-14。状态：采纳（用户拍板："不会接真实支付；产品偏好应该是垂直业务是吗，可以后置，当前这些内容完成后会进入这部分的讨论。"）。

**决定**：

1. **支付通道永久只有 MOCK**：不接任何真实支付渠道（无商户号、无合规义务、无资金流）。`pay_payments.channel` 保持 `MOCK` 单一值；虚拟币闭环（充值 MOCK → credits → 消费/退款）即为最终形态，不再为真实渠道预留未实现分支。G1 待办原 DECISION 3.1.5 关闭。
2. **产品参数（商业数值）后置、先按推荐默认运行**：定价终值、套餐、秒杀折扣/名额/时间窗、退款窗口、订单超时、限流阈值、Kafka 保留期、`quota.reserve_estimate` 等全部走配置化，当前取业界保守默认值（种子价 flash 1/2/2、pro 4/8/8 每千 token；退款窗口 168h；其余沿用既有默认）。最终数值在垂直业务讨论阶段拍板，只改配置不改代码。
3. **单实例部署声明**：部署范围就是这一台 4C8G 服务器、每个服务一个实例。nonce 去重、WsTicketService 内存票据等"进程内状态"在单实例语义下是正确实现；多副本部署视为范围变更，届时需重新决策共享存储方案。G1 待办原 DECISION 3.3.15/17 关闭。
4. **产品外观与能力边界偏好后置**：深色模式、Markdown 渲染范围、长研究任务断点续跑、`web/` legacy 实验室去留等，随垂直业务讨论一并定；本轮不动 web/ 与相关 UI 语义（其下 FIX-NOW 项随之暂缓）。G1 待办原 DECISION 3.5.22/3.6.23 关闭（转为后置项，非废除）。
5. **账户安全策略（第二大块）继续后置**：登录防爆破、密码强度、DevSecrets 熵校验、Swagger prod 屏蔽、审计阻断策略、Python 空 secret 处置、工具白名单语义、CORS 回环口径升级等维持现状，待用户指示后按 OWASP ASVS/NIST 800-63B 标准实现。

**回链**：`docs/G1_BACKLOG_20261214.md` §3 状态更新；冻结契约（错误体、CORS、定价键）不变。
