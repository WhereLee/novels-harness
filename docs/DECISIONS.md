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

