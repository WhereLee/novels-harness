# 2026-12-14 G0-K 门禁加固证据（B-B1 / B-B2 / B-OB3）

> 状态：anchors `--statement` 与资源预算两个 gate 的绕过路径已修复并本地实测；`docs-gates` CI job 已加入但**尚未 push、未在 CI 真跑**。本文件只记录门禁实现与实测，不改变任何锚点状态，不构成里程碑闭合结论。

## 1. 范围与依据

- 审计来源：`docs/evidence/2026-12-14-g0-i-audit-rounds.md` Round B（实现对抗）
  - B-B1：`scripts/anchors_gate.py --statement` 不跑 ID 集合/阶段校验，全闭合副本删 V16、V16→V99、注入 F99 均输出 `STATUS: CLOSED` exit 0。
  - B-B2：`scripts/resource_budget_check.py` 只校验 base 5 服务；额外 `evil: mem_limit: 20000m`、`python-ai: 100m`、`deploy.limits`、双 `-Xmx` 全部 PASS。
  - B-OB3：两个 gate 未接入 CI。
- 环境：Windows + Git Bash；Python 3.13.7；PyYAML 6.0.3（仅用于 workflow 语法校验）；未联网、未安装依赖、未运行 Maven/Docker；git 只读（基线 HEAD `910cb5fe6dd703c531a5cf26f5461bf585da18e1`）。
- 本子代理改动文件（均在允许范围内）：
  - `scripts/anchors_gate.py`
  - `scripts/resource_budget_check.py`
  - `.github/workflows/foundation.yml`（仅新增 job）
  - `docs/evidence/2026-12-14-g0-k-gates-hardening.md`（本文件）
- 未改动：锚点清单、预算文档、STATE、PLAN、DECISIONS、Java/平台代码（`git status` 中这些路径的未提交改动来自其他并行子代理，与本文件无关）。
- 负控制全部使用临时目录副本，真实锚点清单与 `platform/docker-compose.yml` 保持原样。

## 2. Blocker 对照与实现改动

| Blocker | 复现（审计） | 实现改动 | 结果 |
|---|---|---|---|
| B-B1 | 全闭合副本删 V16 / V16→V99 / 注入 F99 → CLOSED exit 0 | `--statement` 在生成任何声明前强制执行与默认 gate 相同的完整性校验：`parse_anchors`（列数/现状词/目标证据）、`check_sets`（57 期望集合，缺/多/未知均失败）、`check_stages`、以及冻结哈希校验（DECISIONS V2-D05 vs `git HEAD` blob，含解析校验）。任何错误 → 逐条 `FAIL:` + `STATEMENT FAIL (n errors)`，退出 1，**不打印任何 STATUS 行**。校验通过后才做 `--ids` 选择与闭合判定 | §3/§4 全部实测符合 |
| B-B2 | `evil: 20000m`、`python-ai: 100m`、`deploy.limits`、双 `-Xmx` 均 PASS | `parse_compose` 现在解析 `services:` 下**全部**服务名（不只是带 mem_limit 的）；`check_compose` 对服务名全集做白名单（5 个已落地 + 6 个 planned，未知服务失败，重复服务失败）；planned 一旦出现必须带 `mem_limit` 且等于预算期望（python-ai→768、rabbitmq→256、prometheus→320、grafana→192、jaeger→320、node-exporter→64），缺失/越界均失败，不再“跳过”；`deploy:` / `limits:` / `resources:` / `mem_reservation:` / `memswap_limit:` / `cpus:` 键（任意缩进）一律报“未纳入预算模型”并带行号失败；`KAFKA_HEAP_OPTS` 中 `-Xmx` 标记必须**恰好一个**且等于 `-Xmx512m`，重复声明 `KAFKA_HEAP_OPTS` 也失败 | §3/§4 全部实测符合 |
| B-OB3 | workflow 无 gate 引用 | `foundation.yml` 新增 `docs-gates` job：`actions/checkout@v7` + `actions/setup-python@v6`（3.12）+ `python scripts/anchors_gate.py` + `python scripts/resource_budget_check.py`；既有 5 个 job 未改动 | §5，YAML 解析通过 |

`--ids` 子集选择语义保留：全闭合副本 `--ids F05a` 仍输出 `STATUS: CLOSED` exit 0（见 §3 S2）；E 行与未知 ID 仍失败（`--statement --ids E01` → `FAIL: E 行无现状列, 不参与闭合判定: E01` + `STATEMENT FAIL` exit 1）。

## 3. 正控制（命令 + 输出）

负控制副本生成脚本（在 Git Bash 中执行，`$tmp` 为 `mktemp -d` 目录；仅改临时副本）：

```bash
python - "$tmp" <<'PY'
import re, sys
from pathlib import Path
tmp = Path(sys.argv[1])
src = Path("docs/CONFORMANCE_ANCHORS_20261213.md").read_text(encoding="utf-8")
ID_RE = re.compile(r"^(F|V|E)\d{2}[a-d]?$")
out = []
for line in src.splitlines():
    s = line.strip()
    if s.startswith("|") and s.endswith("|"):
        parts = s[1:-1].split("|")
        aid = parts[0].strip()
        if ID_RE.match(aid) and aid[0] in ("F", "V"):
            parts[3 if aid[0] == "F" else 2] = " 已闭合 "
            line = "|" + "|".join(parts) + "|"
    out.append(line)
all_closed = "\n".join(out) + "\n"
(tmp / "anchors_all_closed.md").write_text(all_closed, encoding="utf-8")
lines = [l for l in all_closed.splitlines() if not re.match(r"^\|\s*V16\s*\|", l.strip())]
(tmp / "anchors_del_V16.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
lines = [re.sub(r"^\|\s*V16\s*\|", "| V99 |", l.strip())
         if re.match(r"^\|\s*V16\s*\|", l.strip()) else l
         for l in all_closed.splitlines()]
(tmp / "anchors_V16_to_V99.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
ins = []
for l in all_closed.splitlines():
    ins.append(l)
    if re.match(r"^\|\s*F01\s*\|", l.strip()):
        ins.append("| F99 | §1 | 注入行 | 已闭合 | E1 | G0 |")
(tmp / "anchors_inject_F99.md").write_text("\n".join(ins) + "\n", encoding="utf-8")

comp = Path("platform/docker-compose.yml").read_text(encoding="utf-8")
def add_service(text, block):
    ls = text.splitlines()
    i = next(n for n, l in enumerate(ls) if l.strip() == "volumes:" and not l.startswith(" "))
    ls[i:i] = block
    return "\n".join(ls) + "\n"
(tmp / "compose_evil.yml").write_text(add_service(comp, [
    "  evil:", "    image: busybox:1.36", "    mem_limit: 20000m"]), encoding="utf-8")
(tmp / "compose_python_ai_100m.yml").write_text(add_service(comp, [
    "  python-ai:", "    image: python:3.12-slim", "    mem_limit: 100m"]), encoding="utf-8")
(tmp / "compose_python_ai_768m.yml").write_text(add_service(comp, [
    "  python-ai:", "    image: python:3.12-slim", "    mem_limit: 768m"]), encoding="utf-8")
ls = []
for l in comp.splitlines():
    ls.append(l)
    if l.strip() == 'KAFKA_HEAP_OPTS: "-Xmx512m"':
        ls.extend(["    deploy:", "      resources:", "        limits:", "          memory: 2G"])
(tmp / "compose_deploy_limits.yml").write_text("\n".join(ls) + "\n", encoding="utf-8")
(tmp / "compose_double_xmx.yml").write_text(
    comp.replace('KAFKA_HEAP_OPTS: "-Xmx512m"', 'KAFKA_HEAP_OPTS: "-Xmx512m -Xmx2048m"', 1),
    encoding="utf-8")
PY
```

### A0 默认 gate（真实清单）

```text
$ python scripts/anchors_gate.py
F anchors: 26
V anchors: 16
E anchors: 15
total: 57 (expected 57)
frozen sha256 (HEAD:docs/ARCHITECTURE_foundation.md): 9ac7c0bc16a23eee
GATE PASS
EXIT=0
```

### S0 `--statement` 真实清单（42 行仍未闭合，行为不变）

```text
$ python scripts/anchors_gate.py --statement
完成声明 (由锚点清单生成)
生成日期: 2026-12-14
锚点来源: docs/CONFORMANCE_ANCHORS_20261213.md
selected: 42
closed: 0
open: 42
未闭合 ID (42): ...
STATUS: NOT CLOSED
EXIT=1
```

### S1 未篡改的全闭合副本，全量（证明加固后合法 CLOSED 仍可输出）

```text
$ python scripts/anchors_gate.py --statement --anchors "$tmp/anchors_all_closed.md"
完成声明 (由锚点清单生成)
生成日期: 2026-12-14
锚点来源: ...\anchors_all_closed.md
selected: 42
closed: 42
open: 0
STATUS: CLOSED
EXIT=0
```

### S2 未篡改的全闭合副本，`--ids F05a`（证明未误杀 + 子集语义保留）

```text
$ python scripts/anchors_gate.py --statement --ids F05a --anchors "$tmp/anchors_all_closed.md"
...
selected: 1
closed: 1
open: 0
STATUS: CLOSED
EXIT=0
```

### B0 预算 gate 原始 compose

```text
$ python scripts/resource_budget_check.py
PLANNED: compose 尚未包含 python-ai，按计划预留限额，跳过（非失败）
...（其余 5 条 planned 同类提示，略）
BUDGET PASS
内存限额合计: 6080 MiB (上限 6144 MiB)
常驻合计: 9.00 GiB; 余量: 7.00 GiB; 常驻+余量: 16.00 GiB
周任务临时: 1.00 GiB (从余量借位，任务后删除)
compose 限额: commerce-core=896m, kafka=1152m, mysql=1280m, quota-gateway=640m, redis=192m
Kafka 堆: KAFKA_HEAP_OPTS=-Xmx512m
EXIT=0
```

### B1 planned 服务出现且等于预算（768m，证明未误杀）

```text
$ python scripts/resource_budget_check.py --compose "$tmp/compose_python_ai_768m.yml"
PLANNED: compose 已包含 python-ai，mem_limit=768m 与预算一致
...（其余 planned 提示略）
BUDGET PASS
compose 限额: commerce-core=896m, kafka=1152m, mysql=1280m, python-ai=768m, quota-gateway=640m, redis=192m
Kafka 堆: KAFKA_HEAP_OPTS=-Xmx512m
EXIT=0
```

## 4. 负控制（必须失败；均为实测）

### N-a/B-B1：全闭合副本删 V16 行

```text
$ python scripts/anchors_gate.py --statement --anchors "$tmp/anchors_del_V16.md"
FAIL: 缺失 ID (1): V16
FAIL: 锚点总数不符: 实际 56, 期望 57
STATEMENT FAIL (2 errors)
EXIT=1
```

### N-b/B-B1：全闭合副本 V16→V99

```text
$ python scripts/anchors_gate.py --statement --anchors "$tmp/anchors_V16_to_V99.md"
FAIL: 未知 ID: V99
FAIL: 缺失 ID (1): V16
STATEMENT FAIL (2 errors)
EXIT=1
```

### N-c/B-B1：全闭合副本注入良构 F99 行

```text
$ python scripts/anchors_gate.py --statement --anchors "$tmp/anchors_inject_F99.md"
FAIL: 未知 ID: F99
FAIL: 锚点总数不符: 实际 58, 期望 57
STATEMENT FAIL (2 errors)
EXIT=1
```

三个 N 用例输出中均无 `STATUS:` 行，符合“任何清单不自洽不得输出 CLOSED”。

### N-1/B-B2：注入 `evil` 服务（20000m）

```text
$ python scripts/resource_budget_check.py --compose "$tmp/compose_evil.yml"
BUDGET FAIL: 1 项
FAIL: compose 出现未登记服务: evil（仅允许已落地 ['commerce-core', 'kafka', 'mysql', 'quota-gateway', 'redis'] 与 planned ['grafana', 'jaeger', 'node-exporter', 'prometheus', 'python-ai', 'rabbitmq']）
EXIT=1
```

### N-2/B-B2：planned `python-ai: 100m`

```text
$ python scripts/resource_budget_check.py --compose "$tmp/compose_python_ai_100m.yml"
BUDGET FAIL: 1 项
FAIL: compose python-ai mem_limit 不符: 期望 768m 实际 100m（planned 一旦出现即纳入预算，不得跳过）
EXIT=1
```

### N-3/B-B2：kafka 内 `deploy.resources.limits`

```text
$ python scripts/resource_budget_check.py --compose "$tmp/compose_deploy_limits.yml"
BUDGET FAIL: 3 项
FAIL: compose 第 44 行使用未纳入预算模型的资源声明 「deploy:」（deploy/limits/resources 等一律拒绝）
FAIL: compose 第 45 行使用未纳入预算模型的资源声明 「resources:」（deploy/limits/resources 等一律拒绝）
FAIL: compose 第 46 行使用未纳入预算模型的资源声明 「limits:」（deploy/limits/resources 等一律拒绝）
EXIT=1
```

### N-4/B-B2：`KAFKA_HEAP_OPTS: "-Xmx512m -Xmx2048m"`

```text
$ python scripts/resource_budget_check.py --compose "$tmp/compose_double_xmx.yml"
BUDGET FAIL: 1 项
FAIL: KAFKA_HEAP_OPTS 必须恰好包含一个 -Xmx512m，且不得出现其他 -Xmx: '-Xmx512m -Xmx2048m'（实际 -Xmx 标记: ['-Xmx512m', '-Xmx2048m']）
EXIT=1
```

### N-5：E 行仍被 `--statement` 拒绝（回归）

```text
$ python scripts/anchors_gate.py --statement --ids E01
FAIL: E 行无现状列, 不参与闭合判定: E01
STATEMENT FAIL (1 errors)
EXIT=1
```

## 5. CI：`docs-gates` job

`.github/workflows/foundation.yml` 新增（不改动既有 job）：

```yaml
  docs-gates:
    name: docs-gates
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v6
        with:
          python-version: "3.12"
      - name: anchors gate (ID 集合 + 阶段 + 冻结哈希)
        run: python scripts/anchors_gate.py
      - name: resource budget gate (compose 限额全集 + Kafka 堆)
        run: python scripts/resource_budget_check.py
```

- `anchors_gate` 默认模式在 CI 中依赖 `git cat-file HEAD:docs/ARCHITECTURE_foundation.md`；`actions/checkout` 默认 fetch-depth 1 已包含 HEAD 提交树中的该 blob。
- 本地仅做 YAML 语义解析校验（PyYAML `safe_load`）：

```text
$ python -c "import yaml; d=yaml.safe_load(open('.github/workflows/foundation.yml'))"
jobs: ['build-test', 'cross-language', 'secret-scan', 'sca-sbom', 'sast', 'docs-gates']
docs-gates steps: ['actions/checkout@v7', 'actions/setup-python@v6',
  'anchors gate (ID 集合 + 阶段 + 冻结哈希)',
  'resource budget gate (compose 限额全集 + Kafka 堆)']
python: 3.12
YAML PARSE OK
```

- **CI 尚未 push、未真跑**：本地解析通过不等于流水线通过，B-OB3 的 CI 侧证据须 push 后由流水线日志补齐。

## 6. 未解问题与残余

1. **CI 未真跑**：`docs-gates` 只在本地完成 YAML 解析与脚本实测；push 后必须核对 GitHub Actions 中该 job 的绿灯与日志（同时仍等待 B-B3/B-OB1/B-OB2 等其他修复合流）。
2. **workflow 触发路径不含 `docs/**`、`scripts/**`**：`on.push/pull_request.paths` 仅含 `platform/**`、`src/**`、`pyproject.toml`、workflow 自身。锚点清单、预算文档或两个脚本本身的变更不会单独触发 `docs-gates`（compose 在 `platform/**` 内可触发）。本任务为不改动既有触发行为未扩大 paths，需编排者决定是否加入 `docs/**`/`scripts/**`。
3. **compose 解析器为行式正则**：假设 `services:` 子键 2 空格缩进；不支持 YAML 锚点/合并键（`<<`、`x-*`）与多文档。若未来 compose 引入锚点，需先扩展解析器，当前风格下未知服务/越界声明均会被看到。
4. **planned 限额映射硬编码**：`python-ai→python 768` 等由脚本内 `COMPOSE_PLANNED_EXPECTED` 显式映射到 `EXPECTED_LIMITS_MIB`，与预算文档一致，但未从文档自动推导；预算文档改值时需同步脚本（既有口径，本任务未改变）。
5. **`--statement` 现在要求 DECISIONS.md 与冻结文档可读**：这是刻意收紧（冻结哈希校验）；若在无 git 环境运行 statement 会失败，属预期。
6. **两个 gate 脚本尚未被 git 跟踪**：`git status` 显示 `scripts/anchors_gate.py`、`scripts/resource_budget_check.py` 为未跟踪文件（G0-A/G0-B 产物未提交）。若按现状 push，`docs-gates` job 会因找不到脚本失败。编排者提交时必须显式 `git add` 这两个文件（含本子代理修改）。
7. **并行未提交改动**：复跑时工作区存在其他子代理对 compose（restart/healthcheck 等）、workflow（安全 job）与 docs 的未提交修改；本证据只对当前工作区快照负责，合流后需再跑一遍两个 gate。

## 7. K2：触发路径修正

本节为 K2 修复（审计 B-OB3 残余：docs/scripts 变更不触发 docs-gates），**取代 §5 中 job 放置位置与 §6 残余 2 的触发路径限制**；§5 记录的脚本实现与实测仍有效。

### 7.1 改动

1. 新建 `.github/workflows/docs-gates.yml`：
   - `name: docs-gates`；`on.push.branches: [main, feat/foundation]` 与 `on.pull_request`，两者 `paths` 均为：`docs/ARCHITECTURE_foundation.md`、`docs/DECISIONS.md`、`docs/CONFORMANCE_ANCHORS_20261213.md`、`docs/RESOURCE_BUDGET_20261213.md`、`platform/docker-compose.yml`、`scripts/**`、`.github/workflows/docs-gates.yml`。
   - `permissions: contents: read`；单 job `docs-gates`：`actions/checkout@v7` → `actions/setup-python@v6`（3.12）→ `python scripts/anchors_gate.py` → `python scripts/resource_budget_check.py`；无第三方依赖。
2. `.github/workflows/foundation.yml`：删除 K 添加的 `docs-gates` job（含其注释块），避免重复与死触发；其余 5 个 job、trigger、permissions 一律未动（diff 仅删除该 job 段）。
3. 未改动：两个 gate 脚本、锚点清单、预算文档、STATE、DECISIONS、Java/platform 代码；无 git 写操作。

### 7.2 YAML 解析（PyYAML 6.0.3 `safe_load`）

```text
.github/workflows/foundation.yml
  name: foundation
  jobs: ['build-test', 'cross-language', 'secret-scan', 'sca-sbom', 'sast']
  triggers: ['push', 'pull_request']
  permissions: {'contents': 'read'}
  push.paths: ['platform/**', 'src/**', 'pyproject.toml', '.github/workflows/foundation.yml']
.github/workflows/docs-gates.yml
  name: docs-gates
  jobs: ['docs-gates']
  push.branches: ['main', 'feat/foundation']
  push.paths: ['docs/ARCHITECTURE_foundation.md', 'docs/DECISIONS.md',
    'docs/CONFORMANCE_ANCHORS_20261213.md', 'docs/RESOURCE_BUDGET_20261213.md',
    'platform/docker-compose.yml', 'scripts/**', '.github/workflows/docs-gates.yml']
  pull_request.paths: 同上 7 条
  permissions: {'contents': 'read'}
  steps: checkout@v7 / setup-python@v6 (3.12) / anchors gate / resource budget gate
YAML PARSE OK
```

（PyYAML 1.1 把顶层键 `on` 解析为布尔 `True`，解析脚本用 `d.get("on") or d.get(True)` 取回；GitHub Actions 按 YAML 1.2 读作 `on`，不影响语义。）

### 7.3 本地重跑两个 gate（真实输入，未篡改）

```text
$ python scripts/anchors_gate.py
F anchors: 26 / V anchors: 16 / E anchors: 15
total: 57 (expected 57)
frozen sha256 (HEAD:docs/ARCHITECTURE_foundation.md): 9ac7c0bc16a23eee
GATE PASS
EXIT=0

$ python scripts/resource_budget_check.py
...（6 条 planned 跳过提示，略）
BUDGET PASS
内存限额合计: 6080 MiB (上限 6144 MiB)
compose 限额: commerce-core=896m, kafka=1152m, mysql=1280m, quota-gateway=640m, redis=192m
Kafka 堆: KAFKA_HEAP_OPTS=-Xmx512m
EXIT=0
```

### 7.4 残余

1. **新建 workflow 与 gate 输入尚未被跟踪**：`git status`（只读，HEAD `910cb5fe6dd7`）显示 `scripts/anchors_gate.py`、`scripts/resource_budget_check.py`、`docs/CONFORMANCE_ANCHORS_20261213.md`、`docs/RESOURCE_BUDGET_20261213.md`、本证据文件及 `.github/workflows/docs-gates.yml` 均为未跟踪/未提交；若按现状 push，新 workflow checkout 后找不到脚本与输入文档，`docs-gates` 会失败。编排者提交前必须显式 `git add`（含 `docs-gates.yml`）。
2. **CI 首跑待补**：本地 YAML 解析与脚本 PASS 不等于流水线通过；push 后须核对 `docs-gates` workflow 首次运行的绿灯与日志（首次触发可由 `docs-gates.yml` 自身、`scripts/**` 或四份文档任一变更触发）。
3. **死触发已消除但属独立 workflow**：`foundation.yml` 不再重复定义 `docs-gates`；`docs-gates` 只按其自身 paths 触发，若后续再改 `foundation.yml` 不会连带跑文档门禁，反之亦然（预期行为）。

### 7.5 编排者独立复跑（2026-12-14，不属于本单实现）

- statement：全闭合副本 `--ids F05a` → `STATUS: CLOSED` exit 0；全闭合全量 → `STATUS: CLOSED` exit 0；删 V16 → `STATEMENT FAIL` exit 1；V16→V99 → `STATEMENT FAIL` exit 1；注入 F99 → `STATEMENT FAIL` exit 1；真实清单 → `STATUS: NOT CLOSED` exit 1。
- 预算：未知 `evil` 服务 → `FAIL: compose 出现未登记服务: evil` exit 1；`python-ai mem_limit=100m` → `期望 768m 实际 100m` exit 1；`deploy.limits` → `使用未纳入预算模型的资源声明` exit 1；`-Xmx512m -Xmx2048m` → `必须恰好包含一个 -Xmx512m` exit 1；原始 compose → `BUDGET PASS` exit 0。
- 两个 workflow 经 PyYAML `safe_load` 解析通过；`foundation.yml` jobs = build-test/cross-language/secret-scan/sca-sbom/sast，无重复 docs-gates。
