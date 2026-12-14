# V2 基座 STATE

> 协议见 `docs/开发1044.md` §15。本文件是跨会话唯一进度源；压缩或中断后从这里恢复。

## 当前阶段

G0 里程碑已闭合（含用户批准的残余闭合），其中 2026-12-14 G0-S 代码优先独立审查轮发现并闭环两个编码路径鉴权绕过（core `/internal/**` HMAC、网关归属校验），修复经独立复验与 CI 全绿（详见任务板与 `docs/evidence/2026-12-14-g0-s-encoded-path-fix.md`）。当前处于 G1 开工前：需新目标/派单；产品参数仍开放。作战手册 `docs/AGENT_PLAYBOOK_5Y_20261213.md`、差距调研 `docs/RESEARCH_5Y_GAP_20261213.md` 为过程依据。

### G0 任务板

- G0-A 锚点 gate 脚本 + 冻结复算：已验收（2026-12-13；证据 `docs/evidence/2026-12-13-g0-a-anchors-gate.md`；主 agent 复跑 + 独立负控制通过）
- G0-B E14 预算表 + 校验脚本 + compose 限额：已验收（2026-12-13；证据 `docs/evidence/2026-12-13-g0-b-resource-budget.md`；主 agent 复跑 + 独立负控制通过）
- G0-C F20/F05a prod 护栏（profile/fail-fast/CORS/TZ）+ 优雅停机配置：代码与测试通过（2026-12-13；服务器 28 项测试 + 主 agent 独立复跑；证据 `docs/evidence/2026-12-13-g0-c-prod-guards.md`；prod 部署激活与 SIGTERM 在途未完成，转 G0-G，F20/F05a 暂不闭合）
- G0-G compose prod 激活（overlay + 必需 env）+ SIGTERM 在途验证 + runbook 更新：已验收（2026-12-14；主 agent 独立复跑 config 正/负控制 + SIGTERM 证据核验；证据 `docs/evidence/2026-12-13-g0-g-prod-activation-sigterm.md`；core SIGTERM 与真实 prod 冒烟留 G0 闭合）
- G0-C2 E02 readiness 依赖清单（MySQL/Redis，Kafka/Rabbit 不门控）：已验收（2026-12-14；主 agent 独立复跑 31 项测试 BUILD SUCCESS；证据 `docs/evidence/2026-12-14-g0-c2-readiness.md`；残余 MySQL 停机 30s 才 DOWN，留 H1/容量决策）
- G0-H G0 闭合验收：prod 冒烟 + core SIGTERM + 全量 verify + runbook 收口：已验收（2026-12-14；证据 `docs/evidence/2026-12-14-g0-h-closure-verification.md`；注册 201/登录 200/401、双 SIGTERM、`mvn verify` 52 用例全绿；本单不含闭合结论）
- G0-I-A/B/C 独立审计：三轮已收单，均 blocking（A-B1..B4、B-B1..B3+3 观察、C-B1..B6），记录 `docs/evidence/2026-12-14-g0-i-audit-rounds.md`；修复轮 G0-J（生命周期/local-only/prod 密钥/CORS）与 G0-K（statement/预算 gate/CI）进行中；zero_blocking 前禁止“G0 闭合”措辞
- G0-J 修复：A-B2/A-B4/B-B3/B-OB1/B-OB2 + runbook 同步：已交付，复验 PASS 见 G0-L（2026-12-14；证据 `docs/evidence/2026-12-14-g0-j-lifecycle-local-profile.md`；服务器全量 verify 绿）
- G0-K 修复：B-B1 statement 完整性、B-B2 预算全集校验、B-OB3 docs-gates CI job：已交付，复验 PASS 见 G0-L（2026-12-14；证据 `docs/evidence/2026-12-14-g0-k-gates-hardening.md`；K2 独立 workflow 覆盖 docs/scripts 触发）
- G0-L 独立复验：PASS（2026-12-14；Round D 无 blocker；A-B3 push/CI/分支保护仍开放；观察项 5 条已登记于审计记录，建议 H1 处置）
- G0-M 观察项硬化：已验收（2026-12-14；JWT prod 占位值、CORS 精确 host、预算 overlay；证据 `docs/evidence/2026-12-14-g0-m-observations-hardening.md`；Round E 聚焦复验 PASS）
- G0-O 残余硬化：已验收（2026-12-14；DevSecrets 收敛、CORS InetAddress 回环判定、overlay PyYAML 结构扫描；证据 `docs/evidence/2026-12-14-g0-o-residual-hardening.md`；编排者独立复跑 overlay 五类负控制 + O 全量 verify 绿）
- G0-P A-B3 预扫：secret-scan 已预跑（gitleaks 8.30.1；3 条本地 `.env` 真实 key 未跟踪/未入历史、不提交并建议轮换；6 条合成/测试值经 `.gitleaks.toml` 路径白名单；`src/main` 探针仍命中）。证据 `docs/evidence/2026-12-14-g0-p-gitleaks-prescan.md`
- G0-Q A-B3 预扫：已完成（2026-12-14；trivy HIGH/CRITICAL=0、semgrep p/ci=0，负控制均有效；证据 `docs/evidence/2026-12-14-g0-q-ci-prescan.md`）
- G0-R cross-language 预跑：已通过（2026-12-14；Python 13s 就绪、PythonLiveContractTest 1/0 skip、BUILD SUCCESS；证据 `docs/evidence/2026-12-14-g0-r-cross-language-prescan.md`）
- A-B3 交付面：6 个 CI job 均已预验证（build-test/cross-language/secret-scan/sca-sbom/sast/docs-gates）；`git add -n` 清单 60 路径不含 `.env`；未执行 commit/push。工作区 `.env`/`.env.deepseek.bak` 为本地真实 key（gitignore、未跟踪、历史为空），**不得提交**，建议轮换或移出仓库
- G0-F CI 首跑：完成（2026-12-14；push `4637db6`，foundation/docs-gates/checks 全绿、无 findings；edf8e28 修正 always-run 触发面）
- G0 收口：F05a/F20 已迁移“已闭合”；E02/E08/E14 阶段残余（H1 重启/30s ready、部署回滚、Grafana 告警）见 `docs/evidence/2026-12-14-g0-closure.md`
- G0 闭合：**已按用户批准残余闭合**（2026-12-14；用户决定不加分支保护，见 `docs/DECISIONS.md` V2-D08；E08 记部分；`main` 无强制检查/防 force push 为已知残余）；其余 G0 项全部完成并经独立审计与 CI 验证；收尾提交 `cb3e260` 三 workflow 全绿（foundation 49180236683 / docs-gates 49180236662 / checks 49180236691）
- G0-S 代码优先独立审查与修复：zero_blocking（2026-12-14；Round A/B/C 独立审查确证 B1 core `/internal/**` HMAC 编码路径绕过、B2 网关归属鉴权编码路径绕过，修复提交 `8554a7c` 经 Round D 独立复验与 CI 三 workflow 全绿；证据 `docs/evidence/2026-12-14-g0-s-encoded-path-fix.md`；B3 prod overlay MySQL 口令与 B4 备份保留口径按用户指示移出范围，留档待决）
- 仓库代码 wiki + 文档整顿：wiki 以 `git ls-files` 全量清单独立生成（`docs/wiki/`，提交 `05f5e75`）；后续随 V2-D09/D10 源码变更重生成 23 页并新增 3 页，manifest 重建为 550 文件、校验 550/550 通过；`scripts/wiki_validate.py` 增加源文件 sha 漂移检测（页面与清单同时过期不再漏检）（提交 `0d691e7`）；两遍文档清理 `fc0293d`（删除 51 篇过期过程文档）与 `c95d1ed`（按源码事实修订 README/ARCHITECTURE/SCOPE/CODING_PREFERENCES/web-next README/开发1044，归档 开发404 与 PLAN_PYTHON_JAVA，删除 MODEL_RESEARCH 与 HARNESS_CONTRACT，DSH 引用改指 dsh-wiki）；CI 三 workflow 全绿（foundation 49196400692 / checks 49196400847 / docs-gates 49196400857）
- wiki 风险发现提取与分诊：5 个独立只读代理覆盖 20 批次全部 547 页，约 284 条原始发现（带源码行锚，两批次逐字核实）；分诊为本轮已处置 6 项（.gitignore env 忽略、compose-infra-check 精确匹配、两份 .env.example 重建、checks.yml 版本对齐+permissions/concurrency、wiki 两页 DDL 表述修正）/ G1 修复轮（安全→数据一致性→harness 正确性→web-next→工程卫生，逐项须带反例测试）/ 需拍板 26 项 / 观察项；清单 `docs/G1_BACKLOG_20261214.md`，原始报告 `docs/evidence/2026-12-14-wiki-findings-extraction.md`
- V2-D09 支付/额度语义重构（用户授权第一大块全权决策）：软预付结算（在途按实际全额计费、overage 从可用补扣、不足落 unbilled）、按模型定价（(provider,model)+effective_from 唯一键、种子 flash 1/2/2 / pro 4/8/8）、预留按 prompt/max_out 估算钳 reserve-max、部分退款（未消耗×实付单价、一支付可多次退、lot refunded_credits）、秒杀明细实付快照价 + fs limit_snapshot、paid 事件对非 PAID/已退款订单显式 skip+审计；实现经 Round A（21 条裁决，1 偏差修）+ Round B（3 blocker 手算反例修）+ Round D 复验 **zero_blocking**；本地单测 138 绿 + 本地 MySQL 变体 12 绿；CI 三 workflow 全绿（be286ba，foundation 49311650719：RefundPricingFlowIT 12/0/0/0 含三个反例、InternalContractIT 旧契约回归过）；证据 `docs/evidence/2026-12-14-v2d09-payment-refactor-reviews.md`；残余 N1（履约×退款陈旧快照窗口）已登记 G1 待办；CI 以实跑为准
- V2-D10 资源与备份再基线（用户指示 4C8G 内求小占用）：Kafka 降 profile `mq` 默认不启动（全代码库零引用）、mysql 1280→768m、备份常驻 1 份（废除 7 天滚动、口令 defaults 文件、restore 前自动安全 dump）、预留合计 5568MiB/默认常驻 2496MiB；预算表/锚点/PLAN/RUNBOOK/门禁脚本对齐，BUDGET PASS
- V2-D11 无真实支付/产品参数后置/单实例声明（用户拍板 2026-12-14）：支付永为 MOCK 虚拟币闭环；商业数值走配置化+保守默认，垂直业务阶段拍板；nonce/ticket 进程内状态按单实例语义合法；深色模式/Markdown/长任务续跑/web 去留后置；第二大块账户安全维持后置。G1 待办 §3 相应 DECISION 项关闭或转后置（见 `docs/G1_BACKLOG_20261214.md` §0）
- G1 修复轮 A–E 五组已交付（2026-12-15；提交 c848b47/abf03ed/182069d/d1c9cdb/e679391/c2db9f4/49792ea；CI `49792ea` foundation 49336280481 / checks 49336280901 / docs-gates 49336281087 三 workflow 全绿；证据 `docs/evidence/2026-12-15-g1-fix-round.md`）：A 安全 6 项（Round A/B zero_blocking）、B 一致性 9 项（Round B 死锁 blocker → refunded_cents 单点串行化修复，CI 并发 IT 通过）、C harness 16 项（4 blocker + stale 恢复修复，本地 902 passed/4 skip + ruff）、D web-next 9 项（5 轮复验后 Round D5 zero_blocking；随后按用户指示按标准简化：删文本兜底与水位只按 clientMessageId 匹配，净 -598 行、136 用例）、E 卫生（contract test scope、allowEmptyShould(false)、CI 3.12+concurrency、engines/mjs/referrer）；豁免 A4/A7/internal_auth；残余观察清单见证据文档
- 下一步：wiki 页按 G1 源码变更重生成（550 页 sha 漂移待同步）；G1 剩余为 §3 后置项与观察项；垂直业务讨论后拍产品参数；分支保护残余在引入协作者/自动化/部署前重开评估
- G0-D E12/E08 runbook 骨架 + CI 安全门禁：已交付并被后续 CI 首跑覆盖（2026-12-13；证据 `docs/evidence/2026-12-13-g0-d-runbook-ci.md`；G0-F 首跑全绿）
- G0-E P6 完成声明生成 + 阶段列校验（G0-A 残余）：已验收（2026-12-13；默认 gate + 声明正/负控制 + 阶段负控制由主 agent 独立复跑；证据 `docs/evidence/2026-12-13-g0-e-completion-statement.md`；残余：闭合状态未绑定证据路径、里程碑映射人工，M1 前处置）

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

- G1 开工需新目标/派单；修复轮条目从 `docs/G1_BACKLOG_20261214.md` 取（CODE 项走三轮独立审查，DECISION 项待拍板）；G0 任务板与收单记录仅作追溯。
- 每单按手册 §4 派单、§5 验收；里程碑闭合由锚点清单生成，不接受人工"完成"措辞。
- 垂直线 C1–C3 纳入 H4，与基座计费闭环在 L1 一起验收。
- 产品参数拍板后落配置（定价/token 包、抢购、退款/超时、限流阈值、`quota.reserve_estimate`、Kafka 分区/保留、部署目标）。
- 访问控制不变；服务器通道按 1044 §12 使用 SSH 隧道与按需端口。

## 开放决策（产品参数）

- 定价与 token 包；抢购折扣/名额/时间窗；退款窗口与规则；订单超时；限流阈值；`quota.reserve_estimate`；Kafka 保留期；合并后部署目标。

## 证据

- 代码 Wiki（独立生成于仓库内）：`docs/wiki/`——547 个源文件逐页、`manifest.csv` 全量清单、`scripts/wiki_validate.py` 校验器，实测 `coverage: 547/547 pages valid` exit 0；排除项按类计数留痕。作为文档整顿的事实基准。
- `docs/AGENT_PLAYBOOK_5Y_20261213.md`（执行手册与自我提示词）
- `docs/PLAN_5Y_UPGRADE_20261213.md`
- `docs/CONFORMANCE_ANCHORS_20261213.md`
- `docs/RESEARCH_5Y_GAP_20261213.md`
- `docs/agent编码架构时的傻逼行为的原因和预防.md`
- `docs/evidence/2026-12-13-merge-gate-mux-ownership.md`
- `docs/evidence/2026-12-13-env-scan.md`
- `docs/RESEARCH_foundation_20261213.md`
- `docs/ARCHITECTURE_foundation.md`（冻结 SHA 见 DECISIONS V2-D05）
- 版本实证日志：服务器 `/root/workspace/version-probe/`
