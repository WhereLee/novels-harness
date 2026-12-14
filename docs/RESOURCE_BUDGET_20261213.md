# 资源预算表（2026-12-13，G0-B / E14；2026-12-14 按 V2-D10 再基线）

## 1. 依据与优先级

- 依据：`docs/PLAN_5Y_UPGRADE_20261213.md` v2.4 §5 决策 6（资源与部署：固定 4C8G，宿主 7.35GiB）；锚点 `docs/CONFORMANCE_ANCHORS_20261213.md` E14（成本资源：限额合计、磁盘预算表、告警并入 Grafana、流量预算备份≤1G/月、OOM 风险登记）。**2026-12-14 修订（V2-D10，用户指示"4C8G 内求稳定且占用尽可能小"）**：mysql 1280→768、kafka 降为 compose profile `mq`（默认不启动，预算位保留按 planned 校验）、限额合计 6080→5568MiB。
- 优先级：本表是 E14 的唯一数据源；`platform/docker-compose.yml` 的 `mem_limit`、告警阈值和备份流量必须与本表一致。任何数字变更必须先改本表并过 `scripts/resource_budget_check.py`，再改实现，禁止反向悄悄漂移。
- 与冻结架构的关系：本表 §3 覆盖 `docs/ARCHITECTURE_foundation.md` §12 资源列（旧值 1.5G/256M/1G/1G/512M/1.5G/512M），修订记录见 `docs/DECISIONS.md` V2-D07 与 V2-D10；架构正文 SHA 不变，架构重冻结时再生成新 SHA。
- 校验：`python scripts/resource_budget_check.py`；文档中两个 `csv` 代码块是脚本解析入口，修改时保持表头与条目名不变（服务名用简称 core/gateway/python/rabbit/prom/node-exp）。

## 2. 主机事实

| 项 | 值 | 说明 |
|---|---|---|
| 规格 | 4 vCPU / 8G（4C8G） | 固定预算，不新增机器或托管服务 |
| 宿主可用内存 | 7.35GiB | 扣除内核与虚拟化开销后的口径 |
| 容器限额合计 | 5568MiB ≈ 5.44GiB | 11 个服务（含 profile mq 与 planned 预留位），见 §3 |
| 默认常驻上限 | 2496MiB ≈ 2.44GiB | mysql 768 + redis 192 + core 896 + gateway 640（kafka 默认不启动） |
| OS 预留 | ≤1G | systemd、sshd、Docker 守护进程等 |
| 总占用上限 | ≤6.5G | 5.44 + 1.0 ≤ 6.5（< 7.35，留 ~0.85GiB 缓冲） |
| 磁盘 | 40G，已用约 12G（31%） | 2026-12-13 镜像与数据落地后 `df -h` 口径；env-scan 的 3.5G/10% 为早期（镜像拉取前）口径，不作预算基线。70% 水位 → 可用增量约 16G |
| 出口流量 | 免费 20G/月 | 备份 ≤1G/月（≤5%） |

## 3. 内存限额表（MiB）

| 服务 | compose 服务名 | 限额 | 备注 |
|---|---|---|---|
| mysql | mysql | 768 | 8.4，默认 buffer pool 128M，RSS 约 400-500MB（V2-D10） |
| redis | redis | 192 | AOF 开启；本预算不含 maxmemory 策略，见 §8 OOM 登记 |
| kafka | kafka | 1152 | **profile `mq`，默认不启动**（V2-D10：全代码库零引用）；启用时堆 512（`KAFKA_HEAP_OPTS=-Xmx512m`），堆外留 640 |
| core | commerce-core | 896 | Spring Boot 应用 |
| gateway | quota-gateway | 640 | Spring Boot 应用 |
| python | python-ai | 768 | 当前未入 compose，planned |
| rabbit | rabbitmq | 256 | 当前未入 compose，planned（决策 3 采用 A） |
| prom | prometheus | 320 | 当前未入 compose，planned（保留 14d 抓取数据受磁盘 §4 trace 之外的余量约束，见 §8） |
| grafana | grafana | 192 | 当前未入 compose，planned（统一告警入口） |
| jaeger | jaeger | 320 | 当前未入 compose，planned（OTLP 内置） |
| node-exp | node-exporter | 64 | 当前未入 compose，planned |

合计（预留口径）5568MiB ≈ 5.44GiB；默认启动服务合计 2496MiB；+OS≤1G → ≤6.5G。机器可读块（脚本解析）：

```csv
service,limit_mib
mysql,768
redis,192
kafka,1152
core,896
gateway,640
python,768
rabbit,256
prom,320
grafana,192
jaeger,320
node-exp,64
```

## 4. 磁盘预算表（40G，已用约 12G/31%，70% 水位 → 可用增量约 16G；口径见 §2）

口径：**常驻**指部署后长期占用、不随周任务消失的部分；**临时**指周备份/演练等任务期间的峰值占用，任务结束即删，不得计入常驻。常驻分项合计 9.0G，余量（slack）7.0G，9.0 + 7.0 = 16.0G 与可用增量严格对齐。周任务临时 ≤1.0G 从余量借位（临时峰值时余量暂降至 6.0G，删除即恢复 7.0G），不改变常驻合计。

| 项 | 常驻（GiB） | 临时（GiB） | 说明 |
|---|---|---|---|
| images | 1.8 | - | 全部镜像层，含 mysql/redis/kafka/应用/可观测镜像 |
| kafka_retention | 1.5 | - | `retention.bytes` ≤1.5G，3 分区/7 天（决策 2） |
| trace | 2.0 | - | Jaeger/Tempo 持久化，14d（决策 7） |
| jsonl | 1.5 | - | 会话 JSONL 180 天（决策 9） |
| uploads | 2.0 | - | 用户上传卷 |
| backup_resident | 0.2 | - | 服务器常驻**仅 1 份** DB dump（V2-D10：新份成功后删旧份；`-mtime` 滚动删除作废） |
| slack | 7.0 | - | 余量，周任务临时从中借位 |
| weekly_temp | - | 1.0 | 周任务 DB dump + uploads rsync 暂存，拉取校验后即删 |
| 常驻合计 | 9.0 | - | 1.8+1.5+2.0+1.5+2.0+0.2 |
| 可用增量 | 16.0 | - | 9.0（常驻）+ 7.0（余量） |

机器可读块（脚本解析；`weekly_temp` 为临时项，单列，不参与常驻合计）：

```csv
item,size_gib
images,1.8
kafka_retention,1.5
trace,2.0
jsonl,1.5
uploads,2.0
backup_resident,0.2
slack,7.0
weekly_temp,1.0
```

水位换算：40G × 70% = 28G 水位线；已用 12G + 可用增量 16G = 28G，正好压到水位线，不越线。常驻 9.0G 落在增量内，临时 1.0G 借位期间增量占用 10.0G，仍在 16G 内。

## 5. 出口流量预算

| 项 | 预算 | 说明 |
|---|---|---|
| 免费额度 | 20G/月 | 云厂商出口流量 |
| 备份 | ≤1G/月 | 占免费额度 ≤5%；每周 DB dump + uploads 增量 rsync 到本地机 |
| 其他 | 余量 19G | 部署拉取镜像、系统更新等；镜像拉取集中在变更窗口 |

流量纪律：备份压缩加密后传输；服务器侧临时件校验（sha256 + 可恢复性抽检）后立即删除；月演练从服务器最新常驻 dump 恢复，不额外走流量（决策 8；常驻 1 份口径见 V2-D10）。

## 6. 告警阈值（统一并入 Grafana）

| 指标 | 阈值 | 动作 |
|---|---|---|
| 内存使用率 | >85% | Grafana 告警；先查 §8 OOM 登记对应服务，再评估是否突破 4C8G（需报告用户） |
| 磁盘使用率 | >70%（28G/40G） | Grafana 告警；按 §4 清理临时件 → 收缩 retention/trace/JSONL；禁止靠扩容绕过 |
| 备份流量 | >1G/月 | 告警并复核 rsync 增量范围 |

告警合并至 Grafana 统一告警（省 Alertmanager；代价：无聚合/静默高级能力，决策 6 已接受）。指标来源：node-exporter 采集宿主内存/磁盘，cAdvisor 或 node-exporter 采集容器内存。

## 7. 水位检查命令（部署前/变更后/每周巡检）

```bash
# 内存总览与可用量（关注 available 与 buff/cache）
free -m

# 磁盘水位（关注 / 分区 Use% 是否 >70%）
df -h

# 常驻分项快照（在宿主执行；卷路径以 docker volume inspect 为准）
du -sh /var/lib/docker/volumes/btxt-foundation_mysql-data
du -sh /var/lib/docker/volumes/btxt-foundation_kafka-data
du -sh /var/lib/docker/volumes/btxt-foundation_uploads
du -sh /var/lib/docker/volumes/btxt-foundation_redis-data
du -sh /var/lib/docker                                # 镜像层合计，对照 1.8G
du -sh /opt/btxt/traces /opt/btxt/logs/jsonl /opt/btxt/backup  # trace/JSONL/常驻备份，对照 2.0/1.5/0.2G

# 容器实际内存占用（对照 §3 限额）
docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.MemPerc}}'
```

## 8. OOM 风险登记

| 服务 | 风险 | 缓解 |
|---|---|---|
| kafka | JVM 默认堆随宿主内存放大，4C8G 下可能撑爆 1152m 限额 | 必须 `KAFKA_HEAP_OPTS=-Xmx512m`（compose 已落）；脚本断言该配置存在 |
| mysql | innodb 缓冲池与连接缓冲叠加 | 限额 768m（V2-D10），连接数保持默认；>85% 告警时先查慢查询与连接数 |
| redis | AOF 重写时 RSS 翻倍（copy-on-write） | 限额 192m，重写期间关注 `used_memory_rss`；必要时设 `maxmemory`（本表未含，见 §9） |
| commerce-core / quota-gateway | JVM 元空间+堆+直接内存，堆上限由容器限额推导 | 限额 896m/640m；启动后核对 `-XX:MaxRAMPercentage` 生效值 |
| prometheus | 抓取卡基数增长导致内存与磁盘双涨 | 限额 320m；保留 14d；纳入磁盘水位巡检 |
| jaeger | 14d trace 落在 2G 上限内 | 采样错误全留+10%（决策 7）；超限先降采样再谈扩容 |

## 9. 部署前后检查清单

部署前：

1. `python scripts/resource_budget_check.py` 输出 `BUDGET PASS`（文档与 compose 一致）。
2. 宿主 `free -m` available ≥ 3G；`df -h` Use% ≤65%（预留写入空间）。
3. 确认服务集合与 §3 一致：本阶段 compose 仅 5 个服务，其余 6 个为 planned，上线前逐项补入并重新跑脚本。
4. 确认 Kafka `KAFKA_HEAP_OPTS=-Xmx512m` 在 compose environment 中。

部署后：

1. `docker stats --no-stream` 各容器内存低于限额；总 RSS 与 free 差值 < 7.0G。
2. 重启一次 kafka，确认堆参数生效（容器内 `jcmd <pid> VM.flags` 含 `-Xmx512m`）。
3. 检查 Grafana 内存>85%、磁盘>70% 两条告警规则已生效（Grafana 上线前由本表先定义阈值）。
4. 记录一次 `du -sh` 常驻分项基线，与 §4 表对照，偏差 >20% 登记偏差原因。
5. 备份任务首跑：服务器临时件生成→rsync→sha256 校验→删除，`df -h` 回到部署前水位。

## 10. 未决与边界

- python-ai/rabbitmq/prometheus/grafana/jaeger/node-exporter 尚未进 compose（G2/G3 落地），本表已为其预留限额；脚本对缺失服务打印 `planned` 警告，不作为失败。
- Redis `maxmemory`、MySQL innodb 缓冲池显式值、Prometheus retention 的具体参数不在本表冻结范围，属实现细节，但不得突破 §3/§4 数字。
- Grafana 统一告警的规则文件尚未落地（G3），阈值以本表 §6 为准。
