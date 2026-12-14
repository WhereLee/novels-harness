# 五年升级 · 机制锚点清单（2026-12-13）

> 依据：`docs/ARCHITECTURE_foundation.md`（冻结，DECISIONS V2-D05）+ `docs/RESEARCH_5Y_GAP_20261213.md`。
> 纪律（contract-fidelity）：锚点数 = 状态行数，脚本断言；E0 存在不算完成；机制类 ≥E2（行为链），多实例 ≥E3（负控制+双实例）；残余需原文摘录+理由+用户批准。
> 状态口径：缺失 / 部分 / 偏离 / 已实现待回归；所有行为待验收前一律视为未闭合。

## A. 基座（F01–F21）

| ID | 契约位置 | 要求摘要 | 现状 | 目标证据 | 阶段 |
|---|---|---|---|---|---|
| F01 | §6.4/§146 | outbox→Kafka 投递器：独立线程+ShedLock、`btxt.{domain}.v1`、key=aggregate_id、投递成功才 PUBLISHED | 缺失·偏离 | E3 | G2-2 |
| F02 | §5.1/§6.4 | ShedLock 守护 6 个定时任务（关单/抢购推进/对账/两个 outbox 轮询/预留过期） | 缺失 | E3 | G2-1 |
| F03 | §6.4/§149 | `FOR UPDATE SKIP LOCKED`、退避、DEAD、重放、已发布 7 天清理、积压指标 | 部分 | E2 | G2-2 |
| F04 | §230 | nonce Redis 去重 10 分钟（网关/core 共享） | 偏离 | E3 | G2-3 |
| F05a | §230 | HMAC 常量时间、±300s、生产 fail-fast | 已闭合 | E2 | G0-2 |
| F05b | §230 | 时钟偏移告警（指标+规则） | 缺失 | E2 | G3-1 |
| F06 | §233 | 四类限流（登录/注册/抢购/额度预留）滑窗 429 | 缺失 | E2 | G2-3 |
| F07 | §156 | Redis 活动缓存（短 TTL，不参与扣减） | 缺失 | E2 | G2-3 |
| F08 | §153/§7 | 条件扣减防超卖（`sold<quota` 条件更新） | 已实现待回归 | E3 | G2 |
| F09 | §8.1 | 网关预留 + 注入 `reservation_no`；clientMessageId 缺失 400 零上游；余额不足 402；转发失败 release | 缺失 | E3 | G1-1 |
| F10a | §8.2/8.3 | settle/release 幂等、TTL、迟到只记不扣（core 内） | 部分 | E2 | G1 |
| F10b | §8.2 | C1 usage 三路上报（Python 侧，至少一次+幂等） | 缺失 | E3 | H4 |
| F11 | §5.2 | 支付回调验签→`UNIQUE(external_txn_id)`→条件迁移；重放幂等；EXPIRED；pay_callbacks 接线 | 偏离 | E3 | G1-4 |
| F12 | §5.1/5.3/5.4 | 订单状态机条件迁移、超时关单+order.closed、退款窗口/lot 规则 | 已实现待回归 | E2 | 回归 |
| F13 | §4.8 | `common_idempotency` 全接口幂等 | 缺失 | E2 | G1-3 |
| F14 | §9 C2 | 网关注入上下文+归属；Python 侧校验与列表过滤 | 部分 | E3 | H4 |
| F15 | §9 C3 | 导入接线与书状态机（REGISTERED→PARSING→READY） | 缺失 | E2 | H4 |
| F16 | §6.3 | 对账七不变量、逐用户重算、`sold=ACTIVE allocations`、跨源 turn、恢复演练含对账 | 部分 | E2 | G3-1 |
| F17 | §11 | 审计 AOP（登录/注册/管理员）、JSON 日志、trace_id、readiness、优雅停机、保留清理 | 偏离 | E2 | G3-2/3 |
| F18 | §12/13 | compose 全拓扑、CI compose-smoke/contract job、Redis/Kafka Testcontainers | 偏离 | E2 | G2-4 |
| F19 | §12 | 备份保留 7 天；restore 内置对账断言 | 部分 | E2 | G3-1 |
| F20 | §10/§12 | prod profile、双进程密钥 fail-fast、CORS 配置化、时钟 TZ 口径 | 已闭合 | E2 | G0-2 |
| F21a | 调研 minor | 上传路由与类型白名单 | 缺失 | E2 | G3-5 |
| F21b | 调研 minor | 网关大包流式限制（85MB 全缓冲） | 缺失 | E2 | G3-5 |
| F21c | 调研 minor | 418 错误映射 | 缺失 | E1 | G3-5 |
| F21d | 调研 minor | 测试假哈希替换为真实 BCrypt 流程 | 缺失 | E1 | G3-5 |

## B. V1（V01–V16）

| ID | 要求摘要（来源：调研 B + 跨语言契约） | 现状 | 目标证据 | 阶段 |
|---|---|---|---|---|
| V01 | Dockerfile + compose 服务 + restart；优雅停机（jobs/harness dispose） | 缺失 | E2 | H1 |
| V02 | 重启 orphan 恢复（running→failed 60s）；知识 job kill 生效 | 缺失 | E3 | H1 |
| V03 | per-tool timeout，阻塞工具可放弃 | 缺失 | E2 | H2 |
| V04 | WS outbox 有界（触顶 gap/断开，RSS 不越界） | 缺失 | E2 | H2 |
| V05 | cancel 5 秒内 `turn/end=aborted`；不可中断需显式 | 部分 | E2 | H2 |
| V06 | LLM 预算/重试/熔断；清理死配置 | 部分 | E2 | H2 |
| V07 | Redis nonce 跨实例单次 | 缺失 | E3 | H3 |
| V08 | 会话写租约迁 Redis（双副本不双写、无 torn trim 互删） | 缺失 | E3 | H3 |
| V09 | 知识 job/子代理队列：重启可恢复、取消有效 | 缺失 | E3 | H3 |
| V10 | C1 usage 上报（三路、至少一次、幂等键、迟到只记） | 缺失 | E3 | H4 |
| V11 | C2 `X-Btxt-Context` 校验与列表过滤 | 缺失 | E2 | H4 |
| V12 | C3 导入端点与书状态机；parser_job_id 落库 | 缺失 | E2 | H4 |
| V13 | JSON 日志 + request_id/trace 贯穿（含后台/WS）；/metrics | 部分 | E2 | H5 |
| V14 | HMAC 限长/流式验签（消除 80MB 全缓冲）；生产密钥 fail-fast | 部分 | E2 | H5 |
| V15 | JSONL 保留策略；backup 含 python-data，缺失非 0 退出 | 部分 | E2 | H5 |
| V16 | 验收剧本：双实例并发/ kill -9 / 停读 90s / nonce 重放 / restore hash | 缺失 | E3 | H1–H5 |

## C. 里程碑闭合条件

- M1（G0–G1）闭合：F05a/F09/F10a/F11–F13/F20 全部 E2+，其中 F09/F11 E3。
- M2（G2）闭合：F01–F04/F06–F08/F18 全部 E2+，多实例项 E3；两端坐标双命中。
- M3（G3）闭合：F16/F17/F19/F21a–d + F05b E2；E15 基座侧 E2。
- M4（H1–H5）闭合：V01–V15 + F10b 全部 E2+，V02/V07–V10/V16/F10b E3；E15 V1 侧 E2。
- M5（L1）闭合：计费闭环+失败注入全部通过，recon 0 差异。
- 任一里程碑闭合需独立审计（契约盲测/实现对抗/证据审计）zero_blocking；完成声明由本清单生成。
- 所有里程碑另需满足适用 E 项（见 D 节）：E03/E05/E07/E12 全程适用。

## D. 横切基线（E01–E15，E×阶段矩阵）

| ID | 要求 | 阶段 | 证据 |
|---|---|---|---|
| E01 | 故障语义与演练：逐依赖矩阵 + RTO/检测时延记录 | G3/H3 | E3 |
| E02 | 健康与生命周期：readiness 依赖清单=MySQL/Redis（Kafka/Rabbit 降级不门控支付）；优雅停机；restart/限额/healthcheck | G0/H1 | E2 |
| E03 | 可观测三件套：JSON 日志+trace_id、RED/USE、OTel+持久化后端（Jaeger v2/Tempo）；node-exporter；采样（错误全留+10%）/告警/runbook；trace 保留 14d | G3/H5 | E2 |
| E04 | SLO 与容量：可用性+burn-rate+维护窗口；压测=本地机 k6（经隧道，服务端 RED 为主口径）；容量模型 | G3 | E2 |
| E05 | 安全：SAST/SCA/gitleaks/SBOM/镜像扫描/TLS/JWT+密钥轮换/DB 最小权限/审计完整性（资金路径 E3） | G0/G2/G3 | E2/E3 |
| E06 | 数据治理：expand/contract、dry-run+Flyway 锁、回填校验；备份小足迹（服务器≤2 份 DB dump；每周本地增量拉取；流量≤1G/月）；月演练恢复+对账；RPO≤24h/RTO≤2h | G0/G3 | E2 |
| E07 | 测试：覆盖率门禁（计费 85/75+PITest，全局 80/70）；全出站 stub；四类 TC；负控制；故障注入 | 全程 | E2 |
| E08 | 交付：CI 分阶段（含 SBOM/SAST/secret scan）；分支保护；幂等部署；镜像回滚 | G0 | E2 |
| E09 | API 治理：OpenAPI 校验、错误码表、幂等头、分页/大小限制 | G1 | E2 |
| E10 | 性能背压：池/队列有界+指标、慢查询评审、GC/内存预算、拒绝策略 | G3 | E2 |
| E11 | 代码质量：ArchUnit、SpotBugs/ErrorProne、依赖收敛、债务登记 | 全程 | E2 |
| E12 | 运行手册与演练记录 | G0 骨架/G3 完整 | E2 |
| E13 | V1 同标准：容器、mypy strict/bandit/coverage、依赖锁定、测试分层 | H1/H5 | E2 |
| E14 | 成本资源（固定 4C8G/7.35GiB）：限额合计 5568MiB（默认启动 2496MiB；kafka profile mq 默认不启动，见 V2-D10）；磁盘预算表；告警并入 Grafana；流量预算（备份≤1G/月）；OOM 登记 | G0 | E2 |
| E15 | 最小合规：注销/导出/级联删除（MySQL/JSONL/uploads）；Kafka/备份残留书面政策；留存期表（审计≥180 天）；脱敏负测试；账务匿名化保留 | G3/H5 | E2 |
