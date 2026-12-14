# scripts/evidence_provenance.py

- sha256: 6dd6d9159046a607b6b0427075b9ff0fb219578f9e5436518c973f151f3869d7
- category: code
- loc: 51
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

共享的 provenance 采集模块：为证据 JSON 提供当前 commit、代码路径最后提交、工作区脏标记、"忽略 docs/证据"的代码脏标记，以及可复现的命令行串（L2-L7 docstring）。无命令行入口（文件内无 `__main__`），只作为库被 `v1_11b_gate`、`v1_10b_mutations`、`v1_10b_parity`、`v1_10b_evidence_scan`、`v1_11a_e2e`、`v1_11a_ui_gate` 导入。

## 关键实现

- `ROOT`（L14）：`Path(__file__).resolve().parents[1]`，即仓库根。
- `CODE_PATHS`（L15）：`src`、`scripts`、`tests`、`web-next/src`、`pyproject.toml`，定义"代码"范围，docs 与 evidence 产物因此不算脏。
- `provenance()`（L18-L51）：依次执行 `git rev-parse HEAD`、`git log -1 --format=%H -- <CODE_PATHS>`、`git status --porcelain`、`git status --porcelain -- <CODE_PATHS>`；`dirty`/`dirtyCode` 由输出 strip 后是否为空决定（L28-L39）。
- 降级路径（L40-L41）：捕获 `OSError` 与 `subprocess.CalledProcessError`，把 commit/codeCommit 置空串、dirty/dirtyCode 置 None，不向上抛出。
- 返回体（L42-L51）：`commit`、`codeCommit`、`dirty`、`dirtyCode`、`codePaths`（列表副本）、`command`；`command` 固定拼为 `python scripts/<argv0 基名>` 加 `sys.argv[1:]`（L48-L50）。

## 依赖与契约

依赖系统 git 可执行文件与 cwd 可用（调用均带 `cwd=ROOT`）；以 `text=True` 读取输出，未指定 encoding。下游契约：`v1_11b_gate.check_artifact` 要求产物中 `dirtyCode is False`，本模块在 git 不可用时返回 None，会使该门禁失败；`dirty` 为全工作区口径，`dirtyCode` 只覆盖 `CODE_PATHS`。

## 风险与边界

- 异常吞掉后把标记降级为 None：调用方若不显式区分 None 与 False，会把"未知"当作"干净"（`is not False` 才能拦住）。本仓库 gate 用了严格判断，其它消费方无此保证。
- `commit` 与 `dirty` 是多次独立 git 调用，读取之间发生提交时字段可能互不自洽。
- `command` 只保留脚本基名，丢弃调用时的目录前缀，用绝对路径或包装器调用时记录的命令无法直接复现。
- `text=True` 未指定编码，依赖系统默认解码；输出含非 ASCII 路径时解码行为由平台决定，源码内无兜底。
