# 五年标准差距调研（基座 + V1，2026-12-13）

> 方法：两个独立只读调研子代理，分别对 Java 基座线与 Python V1 线做"契约→代码"映射与生产成熟度评估；禁止修改、禁跑构建；结论以代码为准（file 路径均相对仓库根）。
> 用途：`docs/PLAN_5Y_UPGRADE_20261213.md` 的依据。

## A. 基座线（platform/）

### A1 契约一致性（严重度序）

| # | 条款 | 要求摘要 | 状态 | 证据 |
|---|---|---|---|---|
| 1 | §6.4 | outbox→Kafka 投递器、`btxt.{domain}.v1`、key=aggregate_id、成功后 PUBLISHED | 未实现·偏离 | `OutboxMapper.java:27-55`；`FulfillmentService.java:45-79` 查库即"发布"；pom 无 kafka |
| 2 | §6.4/§5.1 | 独立线程 + ShedLock 防多实例重复 | 未实现 | 6 处无锁 `@Scheduled`：FulfillmentService:45、FlashSaleReleaseService:43、OrderTimeoutJob:23、FlashSaleStatusJob:19、ReconService:51、QuotaService:172 |
| 3 | §6.4 | `FOR UPDATE SKIP LOCKED`、退避、DEAD、重放、7 天清理 | 部分 | `OutboxMapper:27-36` 无锁；退避/DLQ 有；无清理 SQL、无积压指标 |
| 4 | §10 | nonce Redis 去重 10 分钟 | 偏离 | `InternalHmacFilter.java:35,90-96` 进程内 Map |
| 5 | §10 | 常量时间、±300s、生产 fail-fast、时钟告警 | 部分 | 常量时间与窗口有；无时钟告警；无 prod profile 生效点 |
| 6 | §10 | 登录/注册/抢购/额度四类限流（Redis 滑窗 429） | 未实现 | 零代码零依赖 |
| 7 | §7 | 条件扣减防超卖；Redis 仅活动缓存 | 已实现/未实现 | `ActivityMapper:161-174`、`UserQuotaMapper:194-208`；活动缓存无 |
| 8 | §8.1 | 网关预留、`clientMessageId` 缺失 400、body 注入 `reservation_no` | 未实现 | `GatewayProxyController:99-112` 原样转发；QuotaService 仅内部 API 可达 |
| 9 | §8.2/8.3 | 三路 usage 聚合幂等、释放、TTL、迟到不扣 | 部分 | QuotaService 完整；Python 零上报；网关转发失败不 release |
| 10 | §5.2 | 回调验签→`UNIQUE(external_txn_id)`→状态迁移；回调可重放 | 偏离 | `PaymentService:62-76` 支付即 SUCCEEDED；`pay_callbacks` 死表；无 EXPIRED |
| 11 | §5.1/5.3/5.4 | 条件迁移、超时关单+order.closed、退款窗口/lot 规则 | 已实现 | OrderMapper:74-98、OrderService:126-138、FlashSaleReleaseService:67-76、RefundService:49-75 |
| 12 | §4.8 | `common_idempotency` 全接口幂等 | 未实现 | 迁移无此表 |
| 13 | §9 C2/C3 | 上下文注入+归属、Python 校验；导入接线/书状态机 | 部分·偏离 | 网关注入有；`PythonImportClient` 仅测试调用；书恒 REGISTERED |
| 14 | §6.3 | 七不变量、逐用户、`sold=ACTIVE allocations`、跨源 turn、恢复演练 | 部分 | `ReconService:28-40` 仅 6 项聚合；restore 不跑对账 |
| 15 | §11 | `@Audit` AOP、audit topic、JSON 日志、trace_id、readiness | 偏离 | 手工 AuditService；无 AOP/topic/trace/JSON/探针/优雅停机 |
| 16 | §12/13 | Compose 全拓扑、compose-smoke/contract job、Redis+Kafka TC | 偏离 | 无 python-ai/prometheus；`foundation.yml` 仅 2 job；仅 MySQL TC |
| 17 | §12 | 备份 7 天、恢复演练含对账 | 部分 | backup 保留 7 天；restore 仅提示对账 |

### A2 五年差距
- **Blocker**：① outbox 无投递器且"本地消费"写成 PUBLISHED；② 6 任务无 ShedLock、outbox 无 SKIP LOCKED；③ 网关不预留额度、不注入 `reservation_no`——`/messages` 可无限免额度调用；④ Redis 四用途全缺；⑤ 生产护栏休眠（无 prod profile、dev 密钥在用）。
- **Major**：⑥ 支付无回调/EXPIRED；⑦ `common_idempotency` 缺表；`QuotaService` 同 key 并发双冻结泄漏；⑧ C3 未接线、C2 Python 未实现；⑨ 审计无 AOP；⑩ 对账缺 3 项、无告警/JSON 日志/trace/readiness/优雅停机/保留清理；⑪ CI 缺 compose-smoke/contract/Redis+Kafka TC/负例。
- **Minor**：时钟时区、上传路由与类型限制、CORS、网关 85MB 全缓冲、418 映射、测试假哈希直插。

## B. V1 线（src/bookfriend/）

### B1 运行形态与状态
- 单进程 uvicorn（`bookfriend/__main__.py`，1 worker）；lifespan 无 shutdown 钩子，jobs/harness 不 dispose。
- 每会话 daemon 线程驱 Agent（`harness/agent/loop.py:311`）；LLM 阻塞 urllib（`llm/transport.py`）；工具 inline（`tools/pipeline.py:715` 仅 timeout 时建池，novel pack 未设）；知识任务 daemon 线程（`knowledge/jobs.py:80`）。
- 会话 JSONL 追加日志（`session/jsonl.py`，checkpoint fsync、torn tail 截断），写租约进程内（`InProcessLeaseManager`，注释自认跨进程属 later seam）；bootstrap 为全部会话注册 read handle，事件全量常驻（`app/runtime.py:908`）；JobRegistry/OutputRing(256KB)/nonce/指标(200)/子代理 resident 全内存。
- 知识库 SQLite 仅派生索引（WAL、每请求新连接、按 mtime 全量 rebuild）。
- 恢复：冷读合成 closer（`session/repair.py`）；`JobRegistry.recover`、`SubagentRuntime.recover` 存在但生产未接线；C1/C2 零实现，C3 无，C0 已实现（`internal_auth.py`）。
- 测试 843：harness 525 / api 50 / 生产 app 72 / server 11 / 领域 185；TestClient 集成仅 7 文件；无压测，仅 300 回合单用户预算。

### B2 五年差距
1. 单实例硬边界：租约/nonce/作业/事件/取消全进程内；双副本共享卷 → JSONL 双写、重复驱动 LLM、鉴权重放。
2. 生命周期缺失：无优雅停机；无 Dockerfile/compose/restart（仅 `live_python_c0.sh` 裸 docker run）；重启后 job/子代理永远 running；知识 job kill 为 no-op。
3. 背压：WS outbox 无界、每事件向所有连接全库广播（`api/fastapi.py:115`）；全会话事件常驻。
4. 超时/取消：工具无 per-tool timeout、阻塞不可剥夺；LLM 5 重试+双协议 fallback 可耗尽 180s 预算；知识链无重试，MAX_RETRIES 死配置；无熔断。
5. 观测/安全：文本日志、request_id 仅 HTTP（后台/WS 为"-"）、无 Prometheus/trace；HMAC 全量缓冲后验签（80MB 上传放大、未认证 DoS）、默认 dev-secret、nonce 内存；JSONL 无保留；backup 缺 python-data 仅打印跳过；clientMessageId 无历史去重。

### B3 中间件机会点（均带失败模式）
- **Redis 写租约**：滚动发布双副本同会话双写、torn trim 互删、双计费 → 多实例安全。
- **Redis nonce**：签名请求重放到另一副本仍通过 → 全局单次。
- **Redis/Kafka 事件总线（mux）**：A 写、B 的 WS 收不到 patch，视图停滞（多网关 worker 必现）→ 跨实例 fanout。
- **队列承载知识 job/子代理**：重启即丢、目录永远 running、kill 无效 → 可恢复可取消。
- **Kafka/outbox 做 C1 用量**：commerce-core 抖动丢用量少计费 → 至少一次。

## C. 两线联动的结构性结论
- 基座 Kafka/Redis 与 V1 的中间件缺口是同一个病：中间件只存在于冻结文本与 compose，未进入代码。
- 计费闭环（网关预留 → Python 上报 C1 → core 结算 → 对账）跨两线，当前两端都断。
- 多实例姿态：基座（内存 nonce/ticket、无锁定时任务）与 V1（内存租约/作业）同为"单机形态 + 分布式叙事"，需成对修复并在双实例下验收。
