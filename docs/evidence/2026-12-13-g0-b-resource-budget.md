# 2026-12-13 G0-B E14 资源预算证据

## 1. 依据与范围

- 计划：`docs/PLAN_5Y_UPGRADE_20261213.md` v2.4 §5 决策 6（固定 4C8G，限额合计 6080MiB≈5.94GiB，+OS≤1G ≤7.0G；Kafka 必须 `KAFKA_HEAP_OPTS=-Xmx512m`；告警内存>85%/磁盘>70% 统一并入 Grafana）与 §5 磁盘预算/出口流量段落（40G、已用 12G、70% 水位、可用增量约 16G；备份 ≤1G/月）。
- 锚点：`docs/CONFORMANCE_ANCHORS_20261213.md` E14（成本资源：限额合计 6080MiB、磁盘预算表、告警并入 Grafana、流量预算、OOM 风险登记）。
- 派单：`docs/AGENT_PLAYBOOK_5Y_20261213.md` §11 G0-B（6080MiB 总和、Kafka `-Xmx512m`、磁盘/流量预算、负控制）。
- 环境：Windows + Git Bash；Python 3.13.7；未运行 docker/mvn；未联网；未安装依赖；git 只读（基线 HEAD `910cb5fe6dd703c531a5cf26f5461bf585da18e1`）。

## 2. 交付物

| 文件 | 说明 |
|---|---|
| `docs/RESOURCE_BUDGET_20261213.md` | 新建：依据、主机事实、内存/磁盘/流量预算、告警阈值、OOM 登记、水位命令、检查清单；两个 csv fenced 块为脚本解析源 |
| `scripts/resource_budget_check.py` | 新建：仅标准库；`--budget/--compose/--root` 覆盖；解析两个 csv 块 + compose 正则；失败聚合输出 |
| `platform/docker-compose.yml` | 修改：5 个 mem_limit 对齐 + Kafka 堆配置（diff 见 §4） |
| `docs/evidence/2026-12-13-g0-b-resource-budget.md` | 本证据 |

## 3. 执行命令与输出

### 3.1 正常校验

命令：

```bash
python scripts/resource_budget_check.py
```

输出（planned 警告逐条裁剪为省略号）：

```text
PLANNED: compose 尚未包含 python-ai，按计划预留限额，跳过（非失败）
PLANNED: compose 尚未包含 rabbitmq，按计划预留限额，跳过（非失败）
...
PLANNED: compose 尚未包含 node-exporter，按计划预留限额，跳过（非失败）
BUDGET PASS
内存限额合计: 6080 MiB (上限 6144 MiB)
常驻合计: 9.00 GiB; 余量: 7.00 GiB; 常驻+余量: 16.00 GiB
周任务临时: 1.00 GiB (从余量借位，任务后删除)
compose 限额: commerce-core=896m, kafka=1152m, mysql=1280m, quota-gateway=640m, redis=192m
Kafka 堆: KAFKA_HEAP_OPTS=-Xmx512m
```

退出码：0（`EXIT=0`）。

### 3.2 静态检查

```bash
python -m py_compile scripts/resource_budget_check.py   # COMPILE_OK
python -m ruff check scripts/resource_budget_check.py   # All checks passed!
```

## 4. 负控制（全部实际执行）

临时件均在 `mktemp -d` 目录生成，用后 `rm -rf`，已确认删除（`TMP_CLEANED=YES`）。

### 4.1 负控制 a：正常运行

见 §3.1：`EXIT=0`，打印 `BUDGET PASS`。

### 4.2 负控制 b：预算文档 mysql 限额改 12800

改动：复制预算文档到临时路径，`mysql,1280` → `mysql,12800`。命令：

```bash
python scripts/resource_budget_check.py --budget "$TMP/budget_bad.md"
```

输出（裁剪 planned 行）：

```text
BUDGET FAIL: 3 项
FAIL: 内存限额不符: mysql 期望 1280 实际 12800 (MiB)
FAIL: 内存限额合计不符: 期望 6080 实际 17600 (MiB)
FAIL: 内存限额合计超上限: 17600 > 6144 (MiB)
```

退出码：1（`NEG_B_EXIT=1`）。

### 4.3 负控制 c：compose kafka 限额改回 1024m

改动：复制 compose 到临时路径，`mem_limit: 1152m` → `mem_limit: 1024m`。命令：

```bash
python scripts/resource_budget_check.py --compose "$TMP/compose_bad.yml"
```

输出（裁剪 planned 行）：

```text
BUDGET FAIL: 1 项
FAIL: compose kafka mem_limit 不符: 期望 1152m 实际 1024m
```

退出码：1（`NEG_C_EXIT=1`）。

### 4.4 附加负控制 d：移除 KAFKA_HEAP_OPTS

改动：复制 compose 到临时路径并删除 `KAFKA_HEAP_OPTS: "-Xmx512m"` 行。命令：

```bash
python scripts/resource_budget_check.py --compose "$TMP/compose_noheap.yml"
```

输出（裁剪 planned 行）：

```text
BUDGET FAIL: 1 项
FAIL: compose kafka environment 缺少 KAFKA_HEAP_OPTS
```

退出码：1（`NEG_D_EXIT=1`）。

## 5. compose diff 摘要

`git diff --stat -- platform/docker-compose.yml`：1 file changed, 6 insertions(+), 5 deletions(-)。

| 服务 | 旧 | 新 |
|---|---|---|
| mysql | 1536m | 1280m |
| redis | 256m | 192m |
| kafka | 1024m | 1152m |
| commerce-core | 1024m | 896m |
| quota-gateway | 512m | 640m |

新增：kafka `environment` 首行 `KAFKA_HEAP_OPTS: "-Xmx512m"`。未新增服务/卷/端口；python-ai/rabbitmq/prometheus/grafana/jaeger/node-exporter 仍不在 compose（planned，脚本仅警告）。

## 6. "常驻 vs 临时"算术

- 常驻分项：images 1.8 + kafka_retention 1.5 + trace 2.0 + jsonl 1.5 + uploads 2.0 + backup_resident 0.2 = 9.0GiB。
- 余量 slack 7.0GiB；9.0 + 7.0 = 16.0GiB = 40G 盘在已用 12G、70% 水位（28G）下的可用增量。
- weekly_temp 1.0GiB 为临时项，从余量借位：周任务峰值期间余量暂降至 6.0GiB（常驻占用 + 临时 = 10.0GiB ≤16.0GiB），拉取校验后删除即恢复 7.0GiB。临时件不计入常驻合计，避免悄悄改变 9.0/7.0/16.0 口径。
- 内存：11 项合计 6080MiB ≈5.94GiB，+OS≤1G → ≤7.0G（宿主 7.35GiB）。当前 compose 5 项合计 4160MiB，planned 6 项合计 1920MiB，两者相加恰为 6080MiB。

## 7. 未解问题与观察

- 计划 v2.4 头部写"限额表统一为 6144MiB"，决策 6 与 E14 写"合计 6080MiB（含 OS≤7.0G）"。本实现按"合计 6080MiB、上限 6144MiB（6080+OS 余度）"理解：脚本断言合计恰为 6080 且 ≤6144。6144 与 6080 的口径差异建议后续在计划中加一句说明，本任务不改 PLAN。
- 6 个 planned 服务（含 Grafana 告警载体）尚未进 compose；告警规则文件未落地，阈值仅冻结在预算文档 §6，G2/G3 落地时需回链本表。
- Redis `maxmemory`、MySQL innodb 缓冲池、Prometheus retention 等实现参数未冻结，属实现细节，但不得突破预算数字；脚本不检查这些。
- 未在真实宿主上执行 `free -m`/`df -h`/`docker stats`（本任务禁止 docker，且为 Windows 开发机）；§7 水位命令为服务器侧巡检口径，待 G2/G3 部署时回填一次实测基线。

## 8. 编排者复核（2026-12-13，主 agent）

- 独立复跑 `python scripts/resource_budget_check.py`：`BUDGET PASS`，内存合计 6080MiB（上限 6144），常驻 9.00 + 余量 7.00 = 16.00GiB，Kafka `-Xmx512m`，退出 0。
- 独立负控制：临时预算副本 `mysql,1280` → `mysql,12800`，脚本退出 1（3 项失败：单项不符、合计 17600 不符、超上限）。
- compose diff 核对：仅 5 个 `mem_limit` 与 `KAFKA_HEAP_OPTS` 变更（+6/-5），未新增服务/端口/卷。
- 观察：脚本对 planned 服务若日后进入 compose 且限额错误，当前不会失败（只跳过）；在 G2/H1 添加这些服务时必须同步扩展校验，否则构成漂移盲区。已记录为后续任务约束。
