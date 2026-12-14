# tests/test_compaction_pruner.py
- sha256: 41df4a4e23e80d5b608b50090a76d8b1da9bdac2d8c17542b5ab8d4adc108c23
- category: test
- loc: 88
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖裁剪配置 PruneConfig 的预算校验与 prune_content 的头尾保留策略。
- 覆盖 prune_session 将旧工具结果替换为影子节点并保持 toolCallId 配对。
- 覆盖 compaction/prune 事件计数、surface 生成号与 surface_entries 的一致性。

## 关键实现
- `_tool_result`（L20-L32）：向会话追加一条 tool/result（turn=1、step=1、指定 toolCallId 与文本），返回事件 seq。
- `test_prune_content_keeps_head_and_tail`（L35-L45）：threshold=100/head=40/tail=20 下，裁剪文本以 40 个 H 开头、20 个 T 结尾、含 MARKER 且总长不超过 threshold；不足阈值的短文本返回 None。
- `test_prune_content_preserves_non_text_blocks`（L48-L56）：两个超阈值 text 块裁剪后文本块仅剩 1 个。
- `test_prune_config_rejects_impossible_budget`（L59-L61）：head+tail 超出 threshold 时 PruneConfig 抛 ValueError。
- `test_prune_session_shadows_old_tool_result_and_keeps_pairing`（L64-L88）：对 500 字符结果执行 prune_session 后结果数 1 且 shadowed_seq 命中原 seq；surface_nodes 末位为新节点且 != 原 seq；derive_messages 末条 toolCallId 仍为 c1 且正文含 MARKER；compaction/prune 事件的 shadowedTokenCount 等于裁剪前 estimate_message 估算值；fold_surface 总量大于 0；surface_entries 每项 message 非空；surface_generation 为 1。

## 依赖与契约
- 被测模块：bookfriend.harness.compaction 的 MARKER/PruneConfig/prune_content/prune_session/surface_entries，以及 bookfriend.harness.meter 的 estimate_message/fold_surface。
- 会话契约：surface_nodes、surface_generation、derive_messages、event_at 均来自 bookfriend.harness.session.Session。

## 风险与边界
- 断言 shadowedTokenCount 等于估算函数输出，估算算法调整会连锁失败。
- 仅覆盖单条工具结果场景，多结果与混合文本块组合未验证。
- 依赖 MARKER 常量内容进入正文，文案修改即打破。
