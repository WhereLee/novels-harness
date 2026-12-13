# G0-A 证据：锚点 gate 第一版（2026-12-13）

> 任务：落地 contract-fidelity 第一条 gate——锚点清单脚本断言 + 冻结哈希按 blob（LF）口径复算。只读 git，未做任何写操作；未运行 Maven/Docker。

## 1. 契约依据

- `docs/agent编码架构时的傻逼行为的原因和预防.md`
  - P1：锚点清单反遗漏作弊——"锚点数必须等于状态行数，脚本断言，禁止手编清单。"
  - P6：完成声明生成制——"完成报告由脚本从锚点清单生成，存在未闭合行即非零退出；人工措辞与清单不一致即阻断。"
- `C:\Users\lrs\.qoder-cn\skills\contract-fidelity\SKILL.md`（只读引用）
  - 条款 2："锚点数 = 状态行数，脚本断言，禁止手编漏项。"
  - 条款 10："完成声明由脚本生成，人工措辞不一致即阻断。"
- 锚点口径来源：`docs/CONFORMANCE_ANCHORS_20261213.md`（A 基座 F01–F21d / B V1 V01–V16 / D 横切 E01–E15）；冻结记录：`docs/DECISIONS.md` V2-D05（SHA-256 `9ac7c0bc…b8e8`，LF 提交内容口径）。

## 2. 实现

`scripts/anchors_gate.py`（Python 3.13，仅标准库）：

- 表格行只认首单元格匹配 `^(F|V|E)\d{2}[a-d]?$` 的 markdown 行；列数按前缀：F=6、V=5、E=4；全单元格非空。
- F/V 现状按 `[·/、]` 拆分，每词必须在 {缺失, 部分, 偏离, 已实现待回归, 已闭合} 内；F/V 目标证据必须 fullmatch `E[123]`；E 行阶段/证据非空。
- 集合断言硬编码：F 26（F05a/b、F10a/b、F21a–d 含字母后缀）、V16、E15，总数 57；缺失/重复/未知 ID 全部失败，集合必须完全相等。
- 冻结复算：从 V2-D05 区块抽取唯一 64 位小写 SHA-256，与 `git cat-file blob HEAD:docs/ARCHITECTURE_foundation.md` 字节流 sha256 比较全值；git 不可用/失败/不一致均失败。工作区为 CRLF、git blob 为 LF（`git ls-files --eol` 显示 `i/lf w/crlf`），因此必须走 blob 口径。
- 成功打印 F/V/E 计数、总数、哈希前缀、`GATE PASS`；失败打印全部错误并 `GATE FAIL`；退出码 0/1。支持 `--anchors` / `--decisions` / `--root`。

## 3. 执行命令与输出（裁剪）

### 3.1 正控制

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

### 3.2 负控制 b：删除 F18 整行（临时副本，用完即删）

```
$ python scripts/anchors_gate.py --anchors <tmp>/b.md
FAIL: 缺失 ID (1): F18
FAIL: 锚点总数不符: 实际 56, 期望 57
GATE FAIL (2 errors)
EXIT_B=1
```

### 3.3 负控制 c：F05a 行复制成重复行（临时副本，用完即删）

```
$ python scripts/anchors_gate.py --anchors <tmp>/c.md
FAIL: 重复 ID: c.md:16 F05a
GATE FAIL (1 errors)
EXIT_C=1
```

### 3.4 补充负控制（哈希门）

```
$ python scripts/anchors_gate.py --decisions <tmp>/d.md   # 记录值改为 64 个 0
FAIL: 冻结哈希不一致: 记录 0000…0000 != 计算 9ac7c0bc…b8e8 (blob HEAD:docs/ARCHITECTURE_foundation.md)
GATE FAIL (1 errors)
EXIT_D=1

$ PATH=/nonexistent python scripts/anchors_gate.py          # git 不可用
FAIL: git 不可用: [WinError 2] 系统找不到指定的文件。
GATE FAIL (1 errors)
EXIT_E=1
```

临时文件均在 `mktemp -d` 目录内创建，脚本结束后 `rm -rf` 删除（已验证目录不存在）。

## 4. 文档格式与规格差异

实际文档与任务给定列数一致（F 6 列、V 5 列、E 4 列），无差异。两处按保守解释实现：

- F01 现状为 `缺失·偏离`，按 `[·/、]` 拆分后两词均合法；F/V 目标证据用 fullmatch，E05 行的 `E2/E3` 位于 E 行证据列，不受此约束（E 行证据仅要求非空）。
- 重复检测以"重复出现即失败"为准，重复行不合并、不覆盖首次出现。

## 5. 改动文件清单

- 新增 `scripts/anchors_gate.py`
- 新增 `docs/evidence/2026-12-13-g0-a-anchors-gate.md`（本文件）

未修改任何其他文件；`docs/CONFORMANCE_ANCHORS_20261213.md`、`docs/STATE.md`、`docs/DECISIONS.md` 均未动；无 git 写操作、无密钥。

## 6. 未解问题

- gate 目前断言"清单与冻结哈希自洽"，尚不校验锚点契约位置（如 `§6.4/§146`）在冻结正文中确有所指；P1 要求的"grep 契约规范性词自动生成锚点"仍未实现，当前锚点集合为人工维护（本脚本只能检出漏行/重复/非法状态，不能检出"从未登记"的机制）。
- 完成声明生成制（P6）仅完成第一半：脚本可判定"存在未闭合行"（现状集合扩展即可），但"从锚点生成声明文本"未实现。
- 阶段列（G0/G2/H4 等）未做集合校验，拼写错误不会被拦截。
- 冻结哈希校验依赖 `HEAD` 中的文档；若冻结文档已改而 DECISIONS 未同步，gate 会失败，这是预期行为，但尚无"旧 SHA 保留为修订版"的多版本核对。

## 7. 编排者复核（2026-12-13，主 agent）

- 独立复跑 `python scripts/anchors_gate.py`：F26/V16/E15、total 57、冻结哈希前缀 `9ac7c0bc16a23eee`、`GATE PASS`，退出 0。
- 独立负控制：临时副本删除 F18 行后运行 `--anchors`，输出 `缺失 ID (1): F18` 与 `实际 56, 期望 57`，退出 1（临时目录已删）。
- diff 核对：本任务仅新增 `scripts/anchors_gate.py` 与本证据；锚点清单、DECISIONS、STATE 均未被本任务改动。
- 残余转入 G0-E：P6 完成声明生成（脚本从锚点清单生成声明文本）尚未实现；P1 的契约规范性词自动生成锚点仍为人工维护。二者不阻断 G0-A 的工具链定位，但须在 M1 闭合前补齐或登记批准。
