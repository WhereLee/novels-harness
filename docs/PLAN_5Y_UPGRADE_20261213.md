# 五年标准升级计划（基座 + V1，2026-12-13，v2.4）

> v2.4：口径更新为"生产级/企业级/五年 + 简历深度与面试拷打优先"；备份改为小足迹任务式（服务器≤2 份 DB dump、每周本地拉取、流量≤1G/月）；告警合并至 Grafana；E15 收敛为最小合规；新增面试拷打清单（§11）。
> v2.3：按固定资源（本机 + 4C8G）重审修订——限额表统一为 6144MiB（含 OS≤7.0G）、Kafka 堆 512m、补 node-exporter 与磁盘预算、SLO/备份量化、MQ 采用 A。
> v2.1：吸收独立五年口径对抗审计（6 项 blocking）——资源预算实体化、E 基线与阶段矩阵、数据底座与合规（E15）、SLO/压测可信化、锚点一物一项、工程门槛升级、MQ 裁决 A′。
> 依据：`docs/RESEARCH_5Y_GAP_20261213.md`；锚点：`docs/CONFORMANCE_ANCHORS_20261213.md`（F/V/E）；纪律：orchestrator-mode + contract-fidelity。

## 0. 标准分层

- **业务参数（你拍板）**：限流阈值、Kafka 分区/保留、MQ 选型、预留粒度、资源与备份成本、审计留存期、对外访问面。
- **工程默认（我负责）**：测试/覆盖率/静态分析/流水线/SLO 初值/采样策略。
- **横切基线 E01–E15**：每个里程碑闭合必须带适用 E 项（见 §0.5 矩阵）。
- **冻结契约**：F/V 锚点（原文行号）。
- **选择准则（v2.4）**：简历深度/面试追问拷打优先——每项保留或裁剪以"能否支撑至少两轮追问 + 有无证据"为判据；裁剪须写明差别与代价。
- **资源约束（用户定）**：仅本机（Windows）+ 云服务器 4C8G（7.5G 可用内存 / 40G 盘，26G 空闲）；开发期不新增机器或托管服务；本地机兼任压测机与备份副本。

## 0.5 横切基线（E×阶段矩阵）

| ID | 要求 | 阶段 | 证据 |
|---|---|---|---|
| E01 | 故障语义与演练：逐依赖矩阵 + RTO/检测时延记录 | G3/H3 | E3 |
| E02 | 健康与生命周期：readiness 依赖清单=MySQL/Redis（Kafka/Rabbit 降级不门控支付）；优雅停机；restart/限额/healthcheck | G0/H1 | E2 |
| E03 | 可观测三件套：JSON 日志+trace_id、RED/USE、OTel+持久化后端（Jaeger v2/Tempo）；node-exporter；采样（错误全留+10%）与告警+runbook；trace 保留 14d | G3/H5 | E2 |
| E04 | SLO 与容量：可用性+burn-rate+维护窗口；压测=本地机 k6（经 SSH 隧道，以服务端 RED 指标为主口径）；容量模型 | G3 | E2 |
| E05 | 安全：SAST/SCA/gitleaks/SBOM/镜像扫描/TLS/JWT+密钥轮换/DB 最小权限/审计完整性（资金路径 E3） | G0/G2/G3 | E2/E3 |
| E06 | 数据治理：expand/contract、迁移前备份+dry-run+Flyway 锁、回填校验；备份=任务→本地→校验→删服务器归档（零常驻）；周演练从本地恢复；RPO≤24h/RTO≤2h；副本局限；重建 runbook | G0/G3 | E2 |
| E07 | 测试：覆盖率门禁（计费 85/75+PITest，全局 80/70）；全出站 wire stub；四类 Testcontainers；负控制；故障注入 | 全程 | E2 |
| E08 | 交付：CI 分阶段（build/static/test/IT/contract/image+SBOM/SAST/secret scan）；分支保护；幂等部署；镜像回滚 | G0 | E2 |
| E09 | API 治理：OpenAPI 校验、错误码表、幂等头、分页/大小限制 | G1 | E2 |
| E10 | 性能背压：池/队列有界+指标、慢查询评审、GC/内存预算、拒绝策略 | G3 | E2 |
| E11 | 代码质量：ArchUnit、SpotBugs/ErrorProne、依赖收敛、债务登记 | 全程 | E2 |
| E12 | 运行手册与演练记录（启停/回滚/恢复/故障处置） | G0 骨架/G3 完整 | E2 |
| E13 | V1 同标准：容器、mypy strict/bandit/coverage、依赖锁定、测试分层 | H1/H5 | E2 |
| E14 | 成本资源（固定 4C8G/7.35GiB）：限额合计 5568MiB（默认启动 2496MiB；kafka profile mq 默认不启动，见 V2-D10）；磁盘预算表；告警并入 Grafana；流量预算（备份≤1G/月）；OOM 风险登记 | G0 | E2 |
| E15 | 最小合规（面试深度）：注销/导出/级联删除（MySQL/JSONL/uploads）；Kafka/备份残留以书面政策声明；留存期表（审计≥180 天）；脱敏负测试；账务匿名化保留 | G3/H5 | E2 |

## 1. 阶段总览

M1=G0→G1；M2=G2；M3=G3；M4=H1→H5；M5=L1。G/H 双轨，L1 收尾。里程碑闭合 = 对应锚点 + 适用 E 项（E2+，多实例/资金 E3）+ 独立审计 zero_blocking。

## 2. 基座阶段

### G0 纠偏与生产护栏
STATE 纠偏；prod 双进程密钥 fail-fast；CORS/TZ；**E14 预算表先行**（限额+磁盘预算+水位门禁；16G/拆分已否决）；readiness 依赖清单；runbook 骨架；CI 安全门禁（gitleaks/SCA/SBOM，E08）。
验收：缺密钥两进程启动失败；prod 冒烟；SIGTERM 在途完成；预算表与水位门禁落盘。

### G1 计费闭环与正确性
网关预留+`reservation_no`（缺 key→400 零上游；余额 0→402；转发失败 release）；QuotaService 并发修复（负控制）；`common_idempotency`；支付回调/EXPIRED/pay_callbacks；E09 幂等头与 OpenAPI 校验。
验收同 v1，全部 E2+，资金路径 E3。

### G2 中间件真实接线
ShedLock×6；outbox→Kafka（SKIP LOCKED、投递成功才 PUBLISHED、保留清理与回放窗口对齐、积压指标、RF=1 书面接受+重建 runbook）；Redis nonce/ticket/限流/缓存；任务队列按决策 3（RabbitMQ 或 Redis Streams）；坐标双命中；四类 Testcontainers；CI compose-smoke/contract。
验收：双实例仅一次执行/发送；PUBLISHED 晚于消费；跨实例 nonce 401；429；重投与 DLX。

### G3 对账、可观测、性能与数据底座
Recon 补 3 项+告警；E03 持久化追踪与面板；审计 AOP；**本地机 k6 经隧道**校准 SLO（可用性+burn-rate）；E01 逐依赖演练（RTO/检测时延）；E06 备份→本地→校验→清理服务器归档+周演练+对账断言；**E15 基座侧**（注销/导出/级联删除/留存/脱敏负测试）；保留清理与磁盘水位。

## 3. V1 阶段

### H1 生命周期与部署
Dockerfile/compose/restart/优雅停机/orphan 恢复（60s failed）/kill 生效；E13 依赖锁定与静态检查。

### H2 超时、背压、取消
per-tool timeout；WS outbox 有界；**fanout 带 seq 与 afterSeq 重同步**；cancel 5s；LLM 预算/熔断；死配置清理。

### H3 中间件
Redis nonce（跨实例）；会话写租约；mux fanout=Redis Pub/Sub（带 seq）；任务/子代理队列按决策 3（ack/DLX/重投/延迟）；重启可恢复、取消有效。

### H4 C1/C2/C3
usage 三路上报（至少一次+幂等）；`X-Btxt-Context` 校验与列表过滤；导入端点与书状态机。

### H5 观测、安全、备份
JSON 日志+trace 贯穿（含后台/WS）；/metrics；HMAC 限长/流式验签；密钥 fail-fast；JSONL 保留；backup 含 python-data（缺失非 0）；**E15 V1 侧**（会话/索引/备份中的 PII 级联）。

## 4. L1 跨线联调门

真实闭环 + 失败注入（core 抖动、重复上报、迟到、outbox 重放、Redis 宕机 fail-closed、Rabbit 宕机 503+恢复重投）。
验收：账实一致、recon 0 差异、重放无重复计费、全链路 trace 可查。

## 5. 决策（业务参数）

| # | 决策 | 默认/建议 |
|---|---|---|
| 1 | 限流阈值 | 登录 5/min/IP+20/min/user；注册 3/h/IP；抢购 2/min/user+全局闸；预留 60/min/user；429+Retry-After；压测校准 |
| 2 | Kafka | 3 分区/7 天；RF=1 需书面接受；outbox 保留 7 天与消费回放窗口对齐（重建 runbook） |
| 3 | MQ（已闭合） | **采用 A**：Kafka+RabbitMQ 4.x+Redis Pub/Sub（预算已含 RabbitMQ）；A-lite 仅作资源实测不支时的 ADR 后备；**B 否决**（RocketMQ 无事务/顺序/延迟需求证据，重、需重冻） |
| 4 | 预留粒度 | 按消息（契约 §8.1），keep-alive 降开销 |
| 5 | C3 队列 | 随 3（A→RabbitMQ；A-lite→Streams） |
| 6 | 资源与部署 | 固定 4C8G（宿主 7.35GiB，实占 1.59G）：限额 mysql1280/redis192/kafka1152(堆512)/core896/gateway640/python768/rabbit256/prom320/grafana192/jaeger320/node-exp64 = 6080MiB≈5.94GiB，+OS≈1G ≤7.0G；告警合并至 Grafana 统一告警（省 Alertmanager；代价：无聚合/静默高级能力）；内存>85%/磁盘>70% 告警；OOM 登记；Kafka 必须 KAFKA_HEAP_OPTS=-Xmx512m；v2.4 实配合计 6080MiB，6144MiB 为含 OS 余度上限 |
| 7 | 追踪后端 | OTel+Jaeger v2/Tempo 持久化（内置 OTLP，不另设 collector）；node-exporter；采样错误全留+10%；trace 保留 14d（≤2G） |
| 8 | 备份（小足迹+流量预算） | 每日：DB dump（压缩加密，服务器保留最近 2 份 ≤0.2G，旧份即删）；每周：DB dump+uploads 增量 rsync 到本地机（校验后删服务器临时件）；月演练从服务器最新 dump 恢复+对账（不额外走流量）；迁移前临时 dump。出口流量预算：备份 ≤1G/月（免费额度 20G，占 ≤5%）；RPO≤24h、RTO≤2h；密钥与备份分离；灾难场景（整机丢失）RPO 最长 7 天（每周外拉） |
| 9 | 审计留存 | 审计≥180 天；应用日志 90 天；会话 JSONL 180 天（注销后按 E15 清理） |

**磁盘预算（40G，已用 12G，70% 水位→可用增量约 16G）**：镜像≤1.8G；Kafka retention.bytes≤1.5G；trace 14d≤2G；JSONL≤1.5G；uploads≤2G；备份常驻≤0.2G（2 份 DB dump）+周任务临时≤1G（拉取后即删）；余量≥7G。**出口流量**：备份≤1G/月（免费 20G，≤5%）。

## 6. 故障矩阵（E01）

| 依赖失效 | 降级 | 恢复 | 演练 |
|---|---|---|---|
| MySQL | 写 503（C5） | 恢复+对账 | G3 |
| Redis | nonce fail-closed 503；限流降级+告警；ticket 重签 | 重连 | G3/H3 |
| Kafka | outbox 积压、履约延迟；支付仍成功 | relay 重试/回放 | G3 |
| RabbitMQ | 新任务 503；在途重投；DLX | 恢复消费 | H3 |
| Python | `/api/**` 502；预留已释放 | 恢复 | G1/L1 |
| 磁盘满 | 备份非 0；写入失败告警；清理 | 清理/扩容 | G3 |
| 证书/时钟 | TLS/时钟偏移告警 | 轮换/校时 | G3 |

每项演练记录 RTO 与检测时延；readiness 仅门控 MySQL/Redis（与 E02 对齐）。

## 7. SLO（G3 压测校准）

可用性 99.5%（单机口径；每月维护窗口≤2h 提前公告；该值为已接受风险，需业务书面确认）；核心 API P99<300ms；mux 帧<150ms；outbox backlog<100 且<5min；错误预算+burn-rate 多窗口告警（5m/1h/6h）；容量模型 G3 压测后成文。压测在本地机（k6，经 SSH 隧道），以服务端 RED 指标为主口径、客户端 P99 注明网络开销；基线入证据。

## 8. 工程默认（升级）

覆盖率：计费域行 85/分支 75 + PITest；全局 80/70；JaCoCo fail-build。Java：SpotBugs+ErrorProne。Python：mypy strict+bandit+coverage≥80%。CI：gitleaks/SAST/SBOM/镜像扫描。依赖更新月度；flaky 隔离与治理规则入 runbook。

## 9. 合规（E15）

注销/导出 API；级联删除覆盖 MySQL/JSONL/uploads（Redis 键按 session 删除）；Kafka/备份残留以书面政策声明（不建自动级联，面试讲清边界与理由）；账务匿名化保留；留存期表；脱敏负测试。

## 10. 执行纪律

执行细则见 `docs/AGENT_PLAYBOOK_5Y_20261213.md`（自我提示词、派单模板、压缩恢复、S1–S12 对策、G0 队列）；orchestrator-mode 派单；contract-fidelity 证据（E0 不算完成）；压缩恢复 STATE→PLAYBOOK→PLAN→锚点→git；完成声明由锚点生成。

## 11. 面试拷打清单（机制 → 追问 → 证据）

| 机制 | 典型追问 | 答案/证据 |
|---|---|---|
| outbox→Kafka | 为什么不直接双写？消息丢了怎么办？ | F01–F03：事务内落 outbox、relay 重试、PUBLISHED 时序、DLQ、重建 runbook |
| ShedLock | 多实例重复执行怎么防？锁持有者挂了？ | F02：双进程仅一次执行日志、锁表记录、锁 TTL |
| Redis nonce/限流 | Redis 挂了怎么办？为什么不参与扣减？ | F04/F06 + 故障矩阵（nonce fail-closed、限流降级告警） |
| RabbitMQ | 为什么任务队列不用 Kafka？ | 决策 3 对比表 + 重投/DLX 证据 |
| 复式账本/lot | 部分消费怎么退？对账恒等式？ | F08/F11/F16：lot 规则、七不变量、负控制 |
| 幂等 | 同 Idempotency-Key 并发？重放？ | F09/F13：唯一键+条件更新+并发测试 |
| 观测 | trace 怎么从网关串到 Python？ | E03：采样策略、链路截图、告警规则 |
| 备份 | 没有异地机房怎么恢复？流量多少？ | 决策 8：2 份 dump+周拉取+月演练+≤1G/月 |
| 容量 | P99 与池参数依据？ | E04：本地压测基线、服务端 RED、容量模型 |
| 多实例 | 网关两副本 ticket 还生效吗？ | F04/G2-3：跨实例 nonce/ticket 测试 |
