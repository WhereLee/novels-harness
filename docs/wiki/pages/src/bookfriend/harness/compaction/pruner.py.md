# src/bookfriend/harness/compaction/pruner.py
- sha256: 20ceeadc6931bdefecef5f76f402c78387de2841a0ed89f3a35ad03090dcf8c1
- category: code
- loc: 112
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 无模型依赖地裁剪超长工具结果：按阈值保留头尾并在中间插入截断标记。
- 在会话 surface 上把裁剪后的 tool/result 以 replace 操作写回，并记录遮蔽信息。
- 产出 PruneResult 列表供上层统计。

## 关键实现
- `MARKER`（L14）：截断标记文本。
- `PruneConfig`（L17-L27）：threshold 默认 8192、head 4096、tail 1024；校验均为合理值且 head+marker+tail 必须不超过 threshold。
- `prune_content`（L30-L56）：仅拼接 text 块长度判断；总长不超过阈值返回 None；否则取头 head 与尾 tail（tail 为 0 时不取尾），把所有 text 块合并替换为单个带标记块，首个 text 位置插入，其余 text 块丢弃，非 text 块原样复制。
- `prune_session`（L59-L109）：遍历 surface_entries 中的 tool/result；无 content 列表则跳过；需裁剪时先 append compaction/prune 事件（shadowedRange 起止同为 entry.seq、shadowedSeqs 单元素、shadowedTokenCount 为原消息估算），再构造替换消息（保留 turn/step 与原 error 字段，若存在），以 `SurfaceOp("replace", entry.seq, entry.seq)` 与 source_event_seqs=(entry.seq,) append 新 tool/result；记录 PruneResult（新 seq、被遮蔽 seq、被遮蔽 tokens、替换后消息）。

## 依赖与契约
- 依赖 `..meter.estimate.estimate_message`、`..session.session.Session`、`..session.types.SurfaceOp`、`.pairing.surface_entries`、`.types.PruneResult`。
- 事件契约：compaction/prune 的 data 需含 shadowedSeqs 与 shadowedTokenCount（与 surface_fold 的读取口径一致）。
- Session 需支持 append(type, data, surface_op=..., source_event_seqs=...)。

## 风险与边界
- 头部硬切到 config.head 字符，可能切断多字节语义或代码块，且不按行边界截断。
- 每个超长结果各产生一个 prune 事件与 replace 事件，事件量随超长结果数线性增长。
- 迭代基于 surface_entries 的快照，写回后新事件不在本轮遍历中。
