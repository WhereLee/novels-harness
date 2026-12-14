# scripts/resource_budget_check.py

- sha256: 542036a902a1d71d208a3f59630866ed4975cf6c1b48a0f5433ec1735696c1ca
- category: code
- loc: 598
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

E14 资源预算门禁（G0-B）：把 `docs/RESOURCE_BUDGET_20261213.md` 中两个 ```csv 代码块（`service,limit_mib` 与 `item,size_gib`）与 `platform/docker-compose.yml` 的 `mem_limit`、Kafka 堆参数做三方对账，并额外校验 prod overlay 不得夹带资源声明（G0-M/G0-O）。V2-D10 起 mysql 降为 768m、kafka 降为 profile mq 默认不启动（保留 1152 预算位、按 planned 规则校验）。成功打印 `BUDGET PASS` 与合计并退出 0，失败逐条打印原因退出 1，文件不可读也返回 1（L546-L555）。

## 关键实现

- 预算常量（L30-L57）：`EXPECTED_LIMITS_MIB` 固化 11 个服务限额——mysql 768（V2-D10 注释：默认 buffer pool 128M、实际 RSS 约 400-500MB）、redis 192、kafka 1152、core 896、gateway 640 等，合计 `TOTAL_LIMIT_MIB=5568`（L46）、上限 `TOTAL_LIMIT_CEILING_MIB=6144`；磁盘侧常驻项 `RESIDENT_ITEMS`（含 `backup_resident`）共 9.0 GiB、余量 7.0、常驻+余量 16.0、周任务临时 1.0，浮点比较用 `close` 容差 0.01（L108-L109）。
- compose 口径（L59-L81）：`COMPOSE_PRESENT_EXPECTED` 只含 4 个默认启动服务（mysql 768/redis 192/commerce-core 896/quota-gateway 640，L62-L67）；kafka 与 python-ai、rabbitmq 等一起进入 `COMPOSE_PLANNED_EXPECTED`（L68-L76）——"出现即校验、缺失仅警告"，一旦在 compose 中出现就必须带 mem_limit 且等于预算期望（G0-K：不得跳过）。`COMPOSE_ALLOWED`（L78-L80）限定 services 下只允许这 11 个名字，任何其他服务直接失败。
- `parse_csv_blocks`（L112-L166）：用 `CSV_BLOCK_RE`（L102-L104）抓取围栏块，仅识别两种表头；行单元格数不为 2、名称重复、数值非整数/浮点分别记失败，缺任一块也记失败。
- `check_memory_block`（L169-L193）：服务名集合必须与期望完全相等，逐项比较限额，再校验合计等于 5568 且不超过 6144。
- `check_disk_block`（L196-L236）：条目集合必须等于常驻项与 `EXTRA_ITEMS` 并集；仅在常驻项齐全时校验常驻合计与常驻+余量，另校验 `weekly_temp` 不超过 `slack`。
- `parse_compose`（L239-L329）：手写缩进解析，0 缩进只认 `services:`，2 缩进解析服务名（`SERVICE_KEY_RE`，L105）并查重，4 缩进读 `mem_limit`（支持块样式续行）与 kafka 的 `KAFKA_HEAP_OPTS`（支持块样式拼接）；任何 `deploy/limits/resources/mem_reservation/memswap_limit/cpus` 行出现即失败并给行号（`FORBIDDEN_RESOURCE_KEY_RE`，L85-L87）。
- `parse_mem_mib`（L332-L337）：只接受 `(\d+)[mM]`，其他单位返回 None 并被报为"单位不受支持"。
- `check_overlay`（L340-L365）：overlay 不存在仅 WARN 跳过；PyYAML 可用时走 `scan_overlay_yaml`→`scan_overlay_node`（L368-L420）递归扫任意层级禁用键与 `<<` 合并键并给出路径/行号，YAML 解析失败即失败；PyYAML 缺失时回退 `scan_overlay_lines`（L435-L452）行扫描并打印警告。
- `check_compose`（L455-L520）：`services` 全集必须落在 `COMPOSE_ALLOWED`；4 个已落地服务缺失即失败；planned 服务缺失仅打印 `PLANNED` 提示，但一旦出现就必须有 `mem_limit` 且等于预算（L483-L503）；Kafka 堆校验按 V2-D10 改为条件式——仅当 compose 声明了 kafka 时才要求 `KAFKA_HEAP_OPTS` 存在、不重复声明且 `-Xmx` 标记恰为 `-Xmx512m`（L505-L520）。
- `main`（L523-L593）：路径默认 `<root>/docs/RESOURCE_BUDGET_20261213.md`、`<root>/platform/docker-compose.yml`、`<root>/platform/docker-compose.prod.yml`，可分别用 `--budget/--compose/--overlay` 覆盖；汇总打印时 Kafka 堆行也仅在存在时输出（L591-L592）。

## 依赖与契约

可选依赖 `pyyaml`（L25-L28），注释声明 CI 固定 `pyyaml==6.0.3`；无 PyYAML 时降级但覆盖变弱。被 `.github/workflows/docs-gates.yml` 以 `python scripts/resource_budget_check.py` 作为预算门禁步骤调用。读取三份文档/编排文件，均以 UTF-8 打开，不使用环境变量，不写任何文件。stdout 经 `reconfigure(encoding="utf-8")` 输出中文（L524-L525）。退出码 0/1。与 `platform/docker-compose.yml` 的硬约束联动：mysql 的 `mem_limit: 768m`、kafka 的 `profiles: ["mq"]`+`KAFKA_HEAP_OPTS=-Xmx512m` 都在本脚本的校验口径内，改 compose 必须同步改这里的期望值。

## 风险与边界

- base compose 用行式缩进解析（L239-L329），不接受 tab 缩进、不支持 `mem_limit` 之外的等价写法（如 `deploy.resources`，会被直接判失败）；YAML 别名/锚点在 base 中同样不被解析。
- 判定以硬编码数额为唯一口径（L33-L81），预算文档或 compose 的合法调整必须同步改脚本；V2-D10 把 kafka 移入 planned 后，kafka 的堆配置校验也只在服务出现时执行。
- overlay 回退模式可能漏检跨文件锚点引用，脚本以 WARN 显式声明该边界（L361-L364）；`visited` 按对象 id 去重（L389-L394），同一节点被别名复用时不重复报错。
- planned 口径使"kafka 从 compose 中消失"不再是失败（仅无 PLANNED 行），预算文档中 kafka 的 1152 行仍被 `check_memory_block` 强制要求——文档与 compose 的 kafka 缺席语义由两处分别把关。
