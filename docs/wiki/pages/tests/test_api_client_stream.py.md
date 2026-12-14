# tests/test_api_client_stream.py
- sha256: 8ab0603d1a6efcd41317a2cf9e1988b716dbe841737169818a2db1d2c739b2ca
- category: test
- loc: 321
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖客户端 ProjectionStream 状态机：idle→awaiting_accept→live→gap/error/ended 的迁移与守卫。
- 覆盖基线快照校验、补丁契约校验、序号缝隙与修复（repair）流程。
- 覆盖新代打开时旧值保留、陈旧代条目/控制帧丢弃、错误帧设置 error 状态。

## 关键实现
- `_open`/`_accept`（L15-L34）：以 open_frame(streamId, generation, seq, client_snapshot(...)) 打开，再发 accept 帧。
- `test_baseline_is_pending_until_accept`（L37-L48）：accept 前 state=awaiting_accept、applied 为空，发 item 抛 PROTOCOL_ERROR；accept 后 live、last_seq=4、applied.transcript=[4]。
- `test_new_generation_keeps_old_values_until_accept`（L51-L61）：打开 gen2 时不清空旧值，accept 后 applied 更新且 generation=2。
- `test_stale_generation_items_are_ignored`（L64-L75）：旧代 item 返回 "stale_generation"，且用旧代再次 open 抛 STALE_GENERATION。
- `test_awaiting_accept_compares_against_the_pending_generation`（L78-L92）：awaiting 期间以挂起代比较，旧代条目 stale，未来代条目抛 PROTOCOL_ERROR。
- `test_patch_contract_is_enforced_on_items_and_repairs`（L95-L131）：未知键或缺少 value 的补丁判 PROTOCOL_ERROR；补丁为空且 seq 有缝隙时返回 "repair:4"；repair 页含非法键或缺 value 也判 PROTOCOL_ERROR 并停留在 gap。
- `test_future_generation_control_frames_are_protocol_errors`（L134-L163）：end/error 帧携带未来代或 error 缺 code 均判 PROTOCOL_ERROR，state 保持 live。
- `test_open_rejects_malformed_snapshots`（L166-L186）：None、缺 projections、负 seq、projections 为列表、未知投影键、投影缺 value 六种畸形快照均判 PROTOCOL_ERROR 且 state 保持 idle。
- `test_ended_stream_requires_a_new_generation`（L189-L200）：结束后同代重开断言失败，新代可进入 awaiting_accept。
- `test_items_and_repairs_require_a_baseline`（L203-L212）：无基线时 item/repair 均判 PROTOCOL_ERROR。
- `test_seq_gap_requires_repair_before_more_items`（L215-L242）：缝隙先返回 repair:4，未修复前再收 item 抛 SEQ_GAP；repair 页覆盖全投影后回到 live 且 applied 更新。
- `test_repair_page_must_cover_applied_projections`（L245-L262）：修复页只含部分投影时判 PROTOCOL_ERROR 并保持 gap。
- `test_stale_end_and_error_keep_the_pending_baseline`（L265-L285）：旧代 end/error 不改变 awaiting_accept，新代 accept 后 live。
- `test_higher_seq_wins_over_late_items`（L288-L304）：seq=5 应用为 "applied"，随后 seq=4 返回 "stale"，值不被回滚。
- `test_error_frame_sets_error_state`（L307-L321）：error 帧抛 StreamProtocolError(ACCESS_DENIED) 且 state=error。

## 依赖与契约
- 被测模块：bookfriend.harness.api（ProjectionStream/StreamProtocolError/item_frame/open_frame 以及 accept/end/error 帧常量）。
- 辅助模块：v1_06_helpers.client_snapshot(seq, transcript=...)，构造客户端快照投影结构。
- 帧契约：open 帧含 streamId/generation/snapshot{seq,projections}；item 帧含 patches[{key,value}]；item 返回值语义为 applied/stale/stale_generation/repair:N。

## 风险与边界
- 校验逻辑为客户端侧，不覆盖服务端产生补丁的合法性（由 mux/服务端用例负责）。
- 修复页要求覆盖全部已应用投影，测试固定了五项投影键，新增投影时 malformed_pages 的构造需同步。
- 依赖具体错误码字符串（PROTOCOL_ERROR/SEQ_GAP/STALE_GENERATION/ACCESS_DENIED），码表改动直接破坏断言。
