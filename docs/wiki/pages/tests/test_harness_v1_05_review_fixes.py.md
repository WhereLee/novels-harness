# tests/test_harness_v1_05_review_fixes.py
- sha256: 37b4cedb1a0d32d1109910c842d5dcfaab2627d028a935128f5db880b4fef437
- category: test
- loc: 562
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 surface 拼接语义：`replace` 操作在邻接节点间换入新节点（L58-L79）。
- 验证裁剪器保留被替换结果之后的节点顺序与消息角色（L82-L110）。
- 覆盖压缩区间选择、token 计量锚点与两次连续压缩（L113-L164、L365-L399、L482-L520）。
- 覆盖 system prompt 段准入收敛、完整段唯一性、非法 source 拒绝（L167-L187、L268-L306）。

## 关键实现
- `_session`/`_user`/`_summary`（L24-L40）构造最小会话、用户消息与 `SummaryOutput`。
- `test_system_head_precedes_claimed_user_message`（L43-L55）：`derive_messages()` 前两位为 system、user，surface 头为 system 事件 seq。
- `test_surface_replace_splices_between_neighbours`（L58-L79）：把 middle 替换为 checkpoint 后 `surface_nodes == (first, checkpoint.seq, last)`。
- `test_pruner_keeps_following_messages_after_replaced_result`（L82-L110）：500 字工具结果被裁掉，尾部用户消息仍是最后节点，角色保持 user/tool/user。
- `test_paired_retain_cut_retreats_instead_of_refusing`（L113-L164）：`select_range` 返回值非空且 `shadowed_seqs` 非空，`validate_region` 不抛错。
- `test_retired_section_admission_converges`（L167-L187）：段 retire 后只下发 1 条 system 更新，准入仅剩 `b`，再次装配无更新。
- `test_model_switch_error_keeps_structured_code`（L196-L217）：`ManualCompactionError(code="MODEL_SWITCH_COMPACTION_FAILED")` 原样进入 `turn/end.reason.error.code`。
- `test_meter_uses_anchor_header_not_latest_header`（L219-L250）：按传入 header 取基线 `510`，不被后续 `change` 请求头覆盖。
- `test_auto_owner_mismatch_is_busy`（L284-L293）：`compact_region` 的 owner 与活动轮不符时报 `ManualCompactionError(code=="busy")`。
- `test_fold_nodes_match_spliced_surface_order`（L309-L362）：replace 后 `TokenMeter` 节点序列严格等于 `surface_nodes`。
- `test_engine_level_inverted_retained_tail_compaction`（L523-L562）：末次摘要的 `shadowedRange.start > end`，system 仍居首位。

## 依赖与契约
- 依赖 `bookfriend.harness.compaction`：`BasicCompactionEngine`、`CompactSpec`、`ManualCompactionError`、`SummaryOutput`、`compact_region`、`select_range`、`validate_region`、`unmatched_compaction_start`、`prune_session`、`PruneConfig`。
- 依赖 `harness.context`（`SystemPrompt`、`apply_system_update`、`read_admission`）、`harness.meter.TokenMeter`、`harness.session`（`SurfaceOp`、`SessionValidationError`）。
- 事件契约：`compaction/start`、`compaction/summary`、`compaction/prune`、`session/end-seed`、`system/message` 的 `source.kind` 取值。
- Agent 侧使用 `v1_04_helpers` 的 `ScriptedAdapter`、`make_loop`、`text_script`、`user_text`。

## 风险与边界
- `test_legacy_system_not_first_is_refused_for_compaction`（L402-L420）只断言异常的字符串包含关系，未锁定异常类型。
- `test_descending_shadow_range_is_accepted`（L253-L265）与 `test_inverted_shadowed_range_accepts_positional_span`（L466-L479）仅校验事件被接受，不校验后续渲染结果。
- 压缩用例以字符数（300/800 字）间接控制 token 规模（L384-L394、L501-L509），计量规则调整会影响触发条件。
- `test_meter_uses_anchor_header_not_latest_header`（L219-L250）传入的 header 与事件中 `initial` 头一致，未覆盖头缺失时的回退分支。
