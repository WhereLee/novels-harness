# src/bookfriend/harness/context/admission.py
- sha256: 0d38c4d08636d3f23dcdbb7f2420219a5d4c0b28635c9b9a9ede615fcba2eddb
- category: code
- loc: 222
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现系统提示的耐久准入（admission）：把 system/message 事件折叠为 AdmissionState，并在组装时决定是否需要写入新的准入快照。
- 处理重试（retry）与压缩摘要后的重建（needs_rebuild）语义，必要时以 replace surface op 替换旧头。
- 提供 system_text 读取当前已准入系统文本，供诊断与摘要使用。

## 关键实现
- `AdmissionState`（L13-L20）：sections（name -> 段落记录）、complete、head_seq、needs_rebuild。
- `_admission_source`（L23-L32）：只认 type=system/message 且 message.source.kind=="system-prompt" 的事件，返回其 source。
- `read_admission`（L35-L79）：按 seq 顺序遍历事件；compaction/summary 只记录最后 seq；每条准入事件清空 sections，按 reset 清 complete，retired 段落移除，active 段落记录 contentIndex/order/text；source.complete 非 None 时更新 complete；`needs_rebuild = last_summary_seq > last_admission_seq`（L70）；最后在 surface_nodes 上逆序找到最近准入事件作为 head_seq。
- `_payload_for`（L82-L121）：把段落渲染为拼接文本与 source 记录（name/state/contentIndex/order/text），可选 reset 标记；消息为 role=system、source.kind=system-prompt。
- `_same_state`（L124-L142）：把现有 sections 与传入段落按 name 归一为 contentIndex/order/text（strip 后）比较，判断是否变化。
- `assemble_system_admission`（L145-L185）：complete 取任一段落；active 过滤 retire 与空文本；retry 且未 needs_rebuild 时返回空（L166-L169），retry 且无 head_seq 同样返回空；状态未变化时返回空；否则返回单条 payload 与待替换的 head_seq。文档注释说明重试不重写头部，除非压缩摘要要求重建，且首次提交即使为空也会写入以保持可观察（L153-L158）。
- `apply_system_update`（L188-L200）：replace_seq 为空时直接 append system/message；否则以 SurfaceOp("replace", replace_seq, replace_seq) 与 source_event_seqs 追加。
- `system_text`（L203-L213）：逆序扫描 surface_nodes 找到最近准入事件并返回 message_text。

## 依赖与契约
- 依赖 `..session.events.message_text`、`..session.session.Session`（events、surface_nodes、event_at、append）、`..session.types`（SessionEvent、SurfaceOp）。
- 事件协议：system/message 的 payload 含 turn/step/message，message.source 描述段落与 complete/reset。
- 折叠与写入对称：read_admission 的字段命名（contentIndex、state、reset、complete）必须与 _payload_for 生成的结构一致。

## 风险与边界
- needs_rebuild 仅比较摘要与准入事件的 seq 先后，不校验摘要覆盖范围，可能触发多余重建。
- `_same_state` 比较时忽略段落 state 字段，仅以 active 段落集合判断，retired 差异依赖 sections 已移除来表达。
- head_seq 仅取 surface 上的准入事件；若头部已被替换出 surface，后续比较可能退化为全量重写。
