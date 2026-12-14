# src/bookfriend/harness/meter/surface_fold.py
- sha256: 336be82a88ee1dae160825f26e83653d5f94a3b109c666a48aad8f0399020644
- category: code
- loc: 104
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 对会话 surface 做价格折叠：按 append/replace 表面操作维护 seq→token 估价节点与总量。
- 识别 compaction/summary 与 compaction/prune 事件中的遮蔽信息，并将其价格并入随后的替换事件。
- 输出节点明细与表面 token 总量供 meter 使用。

## 关键实现
- `SurfacePriceNode`（L13-L18）：seq、heuristic、route 与 shadowed 标记。
- `SurfaceFold`（L21-L36）：surface 字典、total 与 pending_shadows；`surface_tokens` 返回 total；`node_tokens` 按 seq 取 heuristic；`nodes` 输出字典值元组。
- `_shadow_price`（L39-L46）：仅匹配两类压缩事件，要求 shadowedSeqs 为 list 且 shadowedTokenCount 为 int，返回（frozenset seqs, tokens）。
- `fold_surface`（L49-L101）：先收集待配对的遮蔽信息；跳过无 surface_op 的事件；append 直接登记节点并累加；replace 要求 surface_op 的 start/end 非空且都在已折叠表面上、start 位置不晚于 end，按区间移除旧节点、在起始位置插入新节点，并把区间估价合计与被遮蔽供给价取 max 作为扣减；遮蔽信息优先按 source_event_seqs 精确匹配，否则找第一个是 sources 子集的键；最后把未消费的遮蔽信息存入 pending_shadows。

## 依赖与契约
- 依赖 `..session.events.derive_event_message`、`..session.types.SessionEvent` 与 `.estimate.estimate_message`。
- 事件契约：replace 需给出 start_seq/end_seq 且端点必须仍在表面上；压缩事件需带 shadowedSeqs/shadowedTokenCount。
- 与 pruner.py 的写入口径对齐（pruner 写 shadowedRange/shadowedSeqs/shadowedTokenCount）。

## 风险与边界
- 端点不在表面上或顺序颠倒时直接抛 ValueError，回放含被二次替换的历史时可能失败。
- 遮蔽价与区间合计取 max 属于保守估计，若两者口径不同会高估扣减。
- pending_shadows 只是残留记录，不参与后续事件匹配之外的清理。
