# tests/test_compaction_region.py
- sha256: 5e66364d5f3f0dafe78f3a1732e7f0ceda848b30d3f57c3183cc9779f0f73dfb
- category: test
- loc: 150
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 surface 平衡计算：负余额视为损坏、system 头被选择保护。
- 验证 retain_tokens 覆盖整个 surface 时 select_range 返回 None。
- 验证选择端点会扩展到闭合工具调用对（call 与 result 同进退）。
- 验证 validate_region 拒绝拆分工具对与 system 区段，过期测量被拒绝。

## 关键实现
- `_session`（L17-L18）/`_user`/`_call`/`_result`/`_system`（L21-L77）：构造最小事件（用户消息、含 tool-call 的 assistant、tool/result、system/message）并返回 seq。
- `test_negative_balance_is_corrupt`（L80-L84）：没有对应调用的 tool/result 使 balance_profile 抛 UnbalancedSurfaceError。
- `test_selection_protects_system_head`（L87-L98）：selected.start_seq 不等于首个 surface 节点，且选中条目不含 system/message。
- `test_selection_returns_none_when_retain_covers_surface`（L101-L106）：retain_tokens=1000 时返回 None。
- `test_selection_extends_end_to_close_tool_pair`（L109-L124）：call 与 result 是否被遮蔽保持一致，若 call 被选中则 result 必须也在。
- `test_validate_region_rejects_split_pairs_and_system`（L127-L140）：单条 result 或单条 call 抛 UnbalancedSurfaceError；system 区段抛 RangeChangedError；合法区段的 shadowed_seqs 末两项为 (call_seq, result_seq)。
- `test_stale_measurement_is_rejected`（L143-L150）：测量后追加事件再 select_range 抛 RangeChangedError。

## 依赖与契约
- 依赖 bookfriend.harness.compaction（UnbalancedSurfaceError、balance_profile、select_range、surface_entries、validate_region）与 compaction.region.RangeChangedError、harness.meter.TokenMeter、harness.session.Session/SessionHeader。
- 契约：surface_nodes 是参与折叠的节点 seq 序列；select_range 以 TokenMeter 的 nodes 为输入并返回带 start_seq/end_seq/entries/shadowed_seqs 的范围对象。
- 纯内存测试，无文件依赖。

## 风险与边界
- 依赖 session.surface_nodes 的索引位次（如 [-3]、[-2]），事件构成变化会破坏定位。
- 断言依赖 100 字符文本在 token 估算下的阈值行为，估算公式调整会影响选择结果。
- 未覆盖压缩范围含 assistant/attempt 或 compaction 事件自身的边界情形。
