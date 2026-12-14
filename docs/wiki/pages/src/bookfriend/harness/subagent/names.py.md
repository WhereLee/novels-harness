# src/bookfriend/harness/subagent/names.py
- sha256: 66fad3dc9b0dfaefb062991394f3285e6dd0667e4a398154a90928487c596dcc
- category: code
- loc: 79
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义子代理命名规则：合法名字模式、根代理名保留与路径拼接。
- 提供 `NameReservations`，在同一父代理的兄弟节点间保证名字唯一（含并发占位）。
- 以 typed `SubagentError` 表达非法名与重名两类失败。

## 关键实现
- `ROOT_AGENT_NAME = "lead"`（L11）与 `_NAME_PATTERN`（L12）：`^[a-z][a-z0-9-]{0,31}$`，小写字母开头、最长 32 字符。
- `is_agent_name`（L15-L16）：正则整串匹配且排除 `lead`，因此根名不可被子代理占用。
- `join_agent_path`（L19-L21）：过滤空段后以 "/" 连接，全空返回 None，用于把父路径与子名拼成代理路径。
- `NameReservations`（L24-L71）：`_lock`（L28）串行化、`_pending`（L29）按 parent_id 记录在途名字。
- `reserve`（L31-L71）：先取该父的在途集合（L35）；`requested is None` 时从 1 开始找首个未被 committed 与在途占用的 `agent-N`（L36-L40）；显式名先校验合法性（L42-L48，`INVALID_AGENT_NAME`），再查 committed 与在途冲突（L49-L54，`DUPLICATE_AGENT_NAME`）。
- 占位写入在途集合（L56），返回 `(name, release)` 二元组。
- `release`（L59-L69）：幂等（`released` 标志，L61-L63），从在途集合移除，空集合即删除 parent 条目（L65-L69）。

## 依赖与契约
- 依赖 `SubagentError`（L9），错误码字符串必须属于其白名单。
- 调用方：`subagent/runtime.py` 构造 `NameReservations()`（L333），并调用 `is_agent_name`、`join_agent_path`、`ROOT_AGENT_NAME`（L533、L549-L554、L766、L1387）；`subagent/control.py` 用根名做展示（L272）。
- 契约：`committed` 由调用方传入（已落地兄弟名集合），本类只维护在途部分，两者并集才是完整占用视图。
- 命名兜底序列固定为 `agent-1`、`agent-2`…，不保证全局单调。

## 风险与边界
- 若调用方拿不到名字后未执行 release，在途集合常驻，该名字对同父永久占用；本类无超时或清理。
- `release` 闭包只清理 pending，从不回写调用方的 committed 集合，落地登记责任在外部。
- 自动命名与显式命名共用正则约束，但自动名不校验 32 字符上限风险（`agent-N` 远短于上限）。
- `is_agent_name` 对非 str 入参会在 `fullmatch` 处抛 TypeError，未做类型防御。
