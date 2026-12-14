# scripts/resource_budget_check.py

- sha256: a964ff8478287e8f7678ee996a055c188ff2078d16485ffddc7d5b14fe4eed49
- category: code
- loc: 591
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

E14 资源预算门禁（G0-B）：把 `docs/RESOURCE_BUDGET_20261213.md` 中两个 ```csv 代码块（`service,limit_mib` 与 `item,size_gib`）与 `platform/docker-compose.yml` 的 `mem_limit`、Kafka 堆参数做三方对账，并额外校验 prod overlay 不得夹带资源声明（G0-M/G0-O）。成功打印 `BUDGET PASS` 与合计并退出 0，失败逐条打印原因退出 1，文件不可读也返回 1（L546-L555）。

## 关键实现

- 预算常量（L31-L55）：`EXPECTED_LIMITS_MIB` 固化 11 个服务限额，合计 `TOTAL_LIMIT_MIB=6080`、上限 `TOTAL_LIMIT_CEILING_MIB=6144`；磁盘侧区分常驻项 `RESIDENT_ITEMS` 共 9.0 GiB、余量 7.0、常驻+余量 16.0、周任务临时 1.0，浮点比较用 `close` 容差 0.01（L105-L106）。
- `parse_csv_blocks`（L109-L163）：用 `CSV_BLOCK_RE`（L99-L101）抓取围栏块，仅识别两种表头；行单元格数不为 2、名称重复、数值非整数/浮点分别记失败，缺任一块也记失败。
- `check_memory_block`（L166-L190）：服务名集合必须与期望完全相等，逐项比较限额，再校验合计等于 6080 且不超过 6144。
- `check_disk_block`（L193-L233）：条目集合必须等于常驻项与 `EXTRA_ITEMS` 并集；仅在常驻项齐全时校验常驻合计与常驻+余量，另校验 `weekly_temp` 不超过 `slack`。
- `parse_compose`（L236-L326）：手写缩进解析，0 缩进只认 `services:`，2 缩进解析服务名（`SERVICE_KEY_RE`，L102）并查重，4 缩进读 `mem_limit`（支持块样式续行）与 kafka 的 `KAFKA_HEAP_OPTS`（支持块样式拼接）；任何 `deploy/limits/resources/mem_reservation/memswap_limit/cpus` 行前置即失败并给行号（`FORBIDDEN_RESOURCE_KEY_RE`，L82-L84）。
- `parse_mem_mib`（L329-L334）：只接受 `(\d+)[mM]`，其他单位返回 None 并被报为"单位不受支持"。
- `check_compose`（L452-L515）：`services` 全集必须落在 `COMPOSE_ALLOWED`（L75-L77）；5 个已落地服务缺失即失败，6 个 planned 服务缺失仅打印 `PLANNED` 提示，但一旦出现就必须有 `mem_limit` 且等于预算（L480-L500）；Kafka `KAFKA_HEAP_OPTS` 必须存在、不得重复声明，且 `-Xmx` 标记恰为 `-Xmx512m`（L502-L515）。
- `check_overlay`（L337-L362）：overlay 不存在仅 WARN 跳过；PyYAML 可用时走 `scan_overlay_yaml`→`scan_overlay_node`（L365-L417）递归扫任意层级禁用键与 `<<` 合并键并给出路径/行号，YAML 解析失败即失败；PyYAML 缺失时回退 `scan_overlay_lines`（L432-L449）行扫描并打印警告。
- `main`（L518-L587）：路径默认 `<root>/docs/RESOURCE_BUDGET_20261213.md`、`<root>/platform/docker-compose.yml`、`<root>/platform/docker-compose.prod.yml`，可分别用 `--budget/--compose/--overlay` 覆盖；失败计数汇总后一次性打印。

## 依赖与契约

可选依赖 `pyyaml`（L25-L28），注释声明 CI 固定 `pyyaml==6.0.3`；无 PyYAML 时降级但覆盖变弱。读取三份文档/编排文件，均以 UTF-8 打开，不使用环境变量，不写任何文件。stdout 经 `reconfigure(encoding="utf-8")` 输出中文（L519-L520）。退出码 0/1。

## 风险与边界

- base compose 用行式缩进解析（L236-L326），不接受 tab 缩进、不支持 `mem_limit` 之外的等价写法（如 `deploy.resources`，会被直接判失败）；YAML 别名/锚点在 base 中同样不被解析。
- 判定以硬编码数额为唯一口径（L31-L55），预算文档或 compose 的合法调整必须同步改脚本。
- overlay 回退模式可能漏检跨文件锚点引用，脚本以 WARN 显式声明该边界（L357-L361）；`visited` 按对象 id 去重（L389-L391），同一节点被别名复用时不重复报错。
