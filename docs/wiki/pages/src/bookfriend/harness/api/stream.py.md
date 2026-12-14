# src/bookfriend/harness/api/stream.py
- sha256: 0bf2e7a14745399a6ecc01b6135f41f413d55ae8e4599694a197f4da135d0259
- category: code
- loc: 251
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现客户端侧投影流状态机 ProjectionStream：按 generation、accept、repair 与 seq 顺序消化 mux 帧。
- 校验 open 快照与 item/repair 补丁的投影 key 合同，维护 applied 视图与 last_seq。
- 通过 StreamProtocolError 暴露协议错误码（PROTOCOL_ERROR / STALE_GENERATION / STALE_CURSOR / SEQ_GAP 等）。

## 关键实现
- 状态与字段（L18-L29）：state 取 idle / awaiting_accept / live / gap / ended / error；pending_snapshot 与 pending_generation 承载待接受基线；gap_after 记录断点。
- `_check_stream`（L31-L35）拒绝他流帧；`_frame_int`（L37-L44）要求非负整数且排除 bool。
- `_validate_snapshot`（L46-L72）：snapshot 必须是对象，seq 非负整数，projections 为对象，key 必须在 PROJECTION_KEYS 内且每项含 value。
- `open`（L74-L90）：generation 小于当前报 STALE_GENERATION，等于当前且非 idle 报重复 open；校验快照后进入 awaiting_accept。
- `accept`（L92-L117）：仅允许在 awaiting_accept 且有待接受快照时调用；generation 与 seq 必须匹配基线；通过后把快照投影写入 applied，置 live。
- `item`（L119-L159）：generation 小于已知（含 pending）返回 "stale_generation"；大于已知或状态不允许时报错；seq 不大于 last_seq 返回 "stale"；seq 跳号时置 gap 并返回 "repair:<last_seq>"；连续 seq 校验 patches 后应用并返回 "applied"。
- `repair`（L161-L196）：generation 必须等于已接受代次，状态必须是 gap；seq 小于 last_seq 报 STALE_CURSOR；补丁必须覆盖全部已应用 key，否则报错；应用后回到 live。
- `end`（L198-L208）：旧代次 end 被忽略，新代次 end 报错，匹配代次置 ended；`error`（L210-L232）：校验 error.code 后置 error 状态并以服务端 code 抛出 StreamProtocolError。
- `_apply`（L234-L248）：逐个校验补丁 key 在合同内且含 value，全部校验通过后再统一写入 applied，避免部分应用。

## 依赖与契约
- 依赖 `.protocol.PROJECTION_KEYS`，无其他内部依赖。
- 契约：调用方按帧类型分派到 open/accept/item/repair/end/error；item 返回的分派字符串（applied/stale/gap/repair:N）供上层决定是否触发修复页。
- 修复页帧与 item 帧结构相同，额外以 repair=True 标识（由上层路由到 repair 方法）。

## 风险与边界
- `item` 对旧代次帧返回 "stale_generation" 而不是抛错，调用方必须检查返回值而非只看异常。
- repair 要求覆盖所有已应用 key（含 keys 过滤前的集合），订阅裁剪与服务端修复页口径不一致会报 PROTOCOL_ERROR。
- 状态机不自动重连或重置：ended/error 后再收到 item 会直接报错。
