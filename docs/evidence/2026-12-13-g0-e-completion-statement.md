# G0-E 证据：P6 完成声明生成 + 阶段列校验（2026-12-13）

> 任务：补齐 G0-A 两个残余（`docs/evidence/2026-12-13-g0-a-anchors-gate.md` §6）：P6"完成声明由脚本从锚点清单生成"、阶段列集合校验。仅标准库，未联网，未运行 Maven/Docker；git 只读（未做任何写操作）。

## 1. 契约依据

- `docs/agent编码架构时的傻逼行为的原因和预防.md` P6："完成报告由脚本从锚点清单生成，存在未闭合行即非零退出；人工措辞与清单不一致即阻断；未闭合项存在时禁止'完成/就绪/zero_blocking'字样。"
- `C:\Users\lrs\.qoder-cn\skills\contract-fidelity\SKILL.md` 条款 10（"完成声明"节）："由脚本从锚点清单生成，存在未闭合行即非零退出；人工措辞与清单不一致即阻断。未闭合项存在时，禁止'完成 / 就绪 / 生产级 / zero_blocking'字样。"
- 锚点清单 `docs/CONFORMANCE_ANCHORS_20261213.md`：状态口径"缺失 / 部分 / 偏离 / 已实现待回归；所有行为待验收前一律视为未闭合"；行结构 F 6 列 / V 5 列 / E 4 列；E 行为横切基线，无"现状"列。里程碑 M1–M5 定义在 §C，为人工映射，不在本单自动化范围。

## 2. 实现（仅改 `scripts/anchors_gate.py`）

### 2.1 `--statement` 完成声明生成（P6）

- 新增参数 `--statement`（开关）与 `--ids`（逗号分隔，仅可与 `--statement` 同用；单独出现时 argparse 报错退出 2）。
- 选择集：无 `--ids` 时默认全部 F/V 行（清单顺序）；有 `--ids` 时仅取给定 ID，按清单顺序去重。
- ID 校验：E 开头 → 失败并提示"E 行无现状列, 不参与闭合判定"；不在 F/V 期望集合 → "未知 ID"；在期望集合但清单缺行 → "ID 不在锚点清单中"；`--ids` 为空 → "未选择任何锚点"。以上均退出 1。
- 闭合判定：该行"现状"按 `[·/、]` 拆分、去空、去空白后，**全部词均为"已闭合"**才算闭合；其余（含混合如"已闭合·缺失"）一律未闭合。
- 输出：`完成声明 (由锚点清单生成)`、生成日期（运行日 ISO）、锚点来源、`selected/closed/open` 计数、`未闭合 ID (N): ...`、`未闭合明细: ID=现状; ...`（供人工措辞核对）、`STATUS: CLOSED` 或 `STATUS: NOT CLOSED`。全部闭合退出 0，否则退出 1。
- statement 模式下清单存在任何解析错误（含清单不可读）→ 打印 FAIL 与 `STATEMENT FAIL`，退出 1，不生成声明（清单不自洽时拒绝出声明）。该模式不重复执行 ID 集合与冻结哈希校验（P6 只管闭合状态）。
- 默认模式（无 `--statement`）输出与退出码逻辑未改。

### 2.2 阶段列校验

- 新增 `check_stages()`：对每行阶段单元格（F 第 6 列、V 第 5 列、E 第 3 列，0-based 索引 5/4/2）要求匹配 `(?<![0-9A-Za-z])(?:G[0-3]|H[1-5]|L1)(?![0-9])`（即包含 G0/G1/G2/G3/H1/H2/H3/H4/H5/L1 里程碑词），或单元格含"回归"/"全程"。
- 失败信息带行号：`非法阶段: <ID> (行 <n>) 阶段「<值>」 (需含 ... 或为 回归/全程)`；计入 GATE FAIL，退出 1。
- 空阶段单元格由既有"空单元格"检查报错，`check_stages` 跳过以免重复噪声；列数不符行同理跳过（已有报错）。
- 实际清单中 `H1–H5`（V16）、`G0 骨架/G3 完整`（E12）、`G3-2/3`（F17）、`回归`（F12）等写法均按"包含里程碑词"通过；词边界正则避免 `G10`/`XG01` 之类误过。当前清单零改动全量通过（未放宽任何既有规则）。

## 3. 执行命令与输出（裁剪，均为实际运行）

### 3.1 正控制：默认 gate（阶段校验加严后仍通过）

```
$ python scripts/anchors_gate.py
F anchors: 26
V anchors: 16
E anchors: 15
total: 57 (expected 57)
frozen sha256 (HEAD:docs/ARCHITECTURE_foundation.md): 9ac7c0bc16a23eee
GATE PASS
EXIT=0
```

### 3.2 P6 闭合：临时副本 F05a 现状改"已闭合"，`--ids F05a`

```
$ python scripts/anchors_gate.py --anchors <tmp>/cl.txt --statement --ids F05a
完成声明 (由锚点清单生成)
生成日期: 2026-12-13
锚点来源: <tmp>/cl.txt
selected: 1
closed: 1
open: 0
STATUS: CLOSED
EXIT=0
```

### 3.3 同上副本，`--ids F05a,F09`（F09 仍开放）

```
selected: 2
closed: 1
open: 1
未闭合 ID (1): F09
未闭合明细: F09=缺失
STATUS: NOT CLOSED
EXIT=1
```

### 3.4 全量 `--statement`（真实清单，当前多数开放）

```
$ python scripts/anchors_gate.py --statement
selected: 42
closed: 0
open: 42
未闭合 ID (42): F01, F02, F03, F04, F05a, F05b, F06, F07, F08, F09, F10a, F10b,
  F11 ... F21d, V01 ... V16   （42 个 ID 全列，此处截断显示）
STATUS: NOT CLOSED
EXIT=1
```

副本（F05a=已闭合）全量：`selected: 42, closed: 1, open: 41`，`未闭合 ID (41)` 首项 F01、F05a 不在列表，`STATUS: NOT CLOSED`，退出 1。

### 3.5 `--statement --ids E01`（E 行无现状列）

```
$ python scripts/anchors_gate.py --statement --ids E01
FAIL: E 行无现状列, 不参与闭合判定: E01
STATEMENT FAIL (1 errors)
EXIT=1
```

### 3.6 阶段列负控制：临时副本 V05 阶段改"XX"，默认 gate

```
$ python scripts/anchors_gate.py --anchors <tmp>/cl.txt
FAIL: 非法阶段: V05 (行 46) 阶段「XX」 (需含 G0/G1/G2/G3/H1/H2/H3/H4/H5/L1 之一, 或为 回归/全程)
GATE FAIL (1 errors)
EXIT=1
```

### 3.7 补充边界

```
$ python scripts/anchors_gate.py --ids F05a        # 无 --statement
anchors_gate.py: error: --ids 只能与 --statement 一起使用   EXIT=2
$ python scripts/anchors_gate.py --anchors <missing> --statement
FAIL: 锚点文档不可读: ...   STATEMENT FAIL (1 errors)     EXIT=1
$ python scripts/anchors_gate.py --statement --ids F99
FAIL: 未知 ID: F99 (不在 F/V 锚点集合内)   STATEMENT FAIL  EXIT=1
$ python scripts/anchors_gate.py --statement --ids ","    # 空选择
FAIL: --ids 未选择任何锚点   STATEMENT FAIL (1 errors)    EXIT=1
$ python -m py_compile scripts/anchors_gate.py    # OK
$ python -m ruff check scripts/anchors_gate.py    # All checks passed!
```

临时副本均建在 `mktemp -d` 目录，测试后 `rm -rf` 删除（已回验目录不存在）。

## 4. 负控制小结

| 破坏 | 预期 | 实测 |
|---|---|---|
| 阶段=str "XX" | gate 失败并报行号 | FAIL 非法阶段 V05 (行 46)，EXIT 1 |
| 选中 E 行 | 声明失败 | E 行无现状列，EXIT 1 |
| 未知/拼错 ID | 声明失败 | 未知 ID F99，EXIT 1 |
| 部分闭合（F05a+F09） | NOT CLOSED | STATUS: NOT CLOSED，EXIT 1 |
| 全量未闭合清单 | NOT CLOSED | open 42，EXIT 1 |
| 删除/重复行、哈希不一致（G0-A 既有） | gate 失败 | G0-A §3 已证，本次未改其逻辑，回归通过（§3.1） |

## 5. P6 结论

- 脚本现可**生成**完成声明文本（日期/计数/STATUS/未闭合列表），存在未闭合行即非零退出；当前清单 42 项 F/V 全未闭合 → `STATUS: NOT CLOSED` / EXIT 1，与锚点清单"所有行为待验收前一律视为未闭合"一致。人工报告应引用脚本输出的 STATUS 与未闭合列表，不得自拟"完成/就绪"措辞。

## 6. 改动清单

- 修改 `scripts/anchors_gate.py`（新增 `--statement`/`--ids`、`check_stages()` 及阶段列断言；默认模式输出与退出码不变）
- 新增 `docs/evidence/2026-12-13-g0-e-completion-statement.md`（本文件）

未修改锚点清单、STATE、DECISIONS、其他脚本；无 git 写操作；无密钥。

## 7. 未解问题

- **里程碑映射仍需人工**：M1–M5 与 F/V 的对应在清单 §C 是散文描述，脚本只校验阶段列词法合法性，不做"某里程碑全部行已闭合"的聚合判定；后续可加 `--milestone M1` 映射表（需清单补机器可读映射）。
- **闭合状态无证据路径绑定**：闭合仅信"现状"文本，脚本无法核对声明"已闭合"的行是否真挂 E2/E3 行为链证据（清单只有目标证据等级列，无已实现证据路径列）。
- **"人工措辞与清单不一致即阻断"仅覆盖脚本生成面**：脚本产出规范文本，但目前没有对人工报告做"完成/就绪/zero_blocking"字样扫描的反向 gate。
- **阶段校验为词法级**：接受单元格含合法里程碑词即可（如 `G0 骨架/G3 完整`），不做阶段-现状-证据一致性交叉校验（如 G0 阶段行不应为"已实现待回归"）。
- statement 模式有意不执行 ID 集合/冻结哈希校验；若需"声明 + gate 一步完成"，可由调用方串联两次运行。

## 8. 编排者复核（2026-12-13，主 agent）

- 独立复跑默认 `python scripts/anchors_gate.py` → GATE PASS，退出 0；`--statement --ids F05a` 对真实清单 → STATUS NOT CLOSED，退出 1。
- 独立正控制：临时副本 F05a 现状改"已闭合" → `--statement --ids F05a` → STATUS CLOSED，退出 0。
- 独立阶段负控制：临时副本 V05 阶段改"XX" → `FAIL: 非法阶段: V05 (行 46)`，GATE FAIL，退出 1。
- 改动范围核对：仅 `scripts/anchors_gate.py` 与本证据；G0-A 默认逻辑回归通过。
- 残余升级为 M1 闭合前必须处置：①"已闭合"仅信现状文本，未绑定证据路径；②里程碑 M1–M5 的锚点集合仍靠人工传入 `--ids`。M1 前须补"已闭合行 ↔ docs/evidence 证据"校验或独立审计逐行留痕，并在 STATE 记录。
