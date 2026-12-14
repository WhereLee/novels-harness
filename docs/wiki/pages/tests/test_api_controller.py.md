# tests/test_api_controller.py
- sha256: 2f5be146572a08e9644dab61f9e1a3c3e900adebb4d8d4cdea9e0dd4b52e0be3
- category: test
- loc: 161
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 HarnessSessionService 快照：五个默认投影、seq 与 viewSchema 命名。
- 验证补丁只包含变更键、未变键不刷新、分页返回完整值供修复。
- 验证越界游标/负游标错误码、patches_since 每提交 seq 一帧且可重放到当前快照。
- 验证重新注册会话使折叠缓存失效、按 principal 过滤会话列表、默认仅 owner 授权与未知会话 NOT_FOUND。

## 关键实现
- `test_snapshot_contains_all_five_projections`（L11-L24）：projections 键集合为 transcript/sessionList/activeTurn/latestTurn/pendingAsk；每个条目 viewSchema 等于 "<key>.v<stateVersion>" 且 key 一致。
- `test_patches_only_include_changed_keys`（L28-L53）：追加 assistant/message 后补丁含 transcript 与 sessionList，且每条补丁 viewSchema 自洽。
- `test_patches_do_not_refresh_unchanged_keys`（L55-L60）：以当前快照为基线请求补丁返回空列表。
- `test_read_page_returns_full_values_for_repair`（L63-L71）：read_page(0, keys=("transcript",)) 返回 repair=True 与只为 transcript 的完整补丁，value.messages 非空。
- `test_read_page_rejects_ahead_cursor_and_negative`（L73-L80）：游标 999 为 STALE_CURSOR，-1 为 PROTOCOL_ERROR。
- `test_patches_since_yields_one_frame_per_committed_seq`（L83-L109）：新提交 seq 3、4 各一帧；逐帧应用补丁后的值与当前快照 projections 的 value 完全相等。
- `test_reregistering_a_session_invalidates_the_fold_cache`（L112-L138）：替换为不同事件的新会话后，从 0 重放得到的 transcript/sessionList 与当前快照一致。
- `test_session_list_filters_by_principal`（L141-L147）：owner 看到 [{"id": "s1", "seq": 2}]，guest 为空。
- `test_authorizer_defaults_to_owner_only`（L150-L154）：默认 owner 可授权，guest 不可；自定义 authorizer 恒 False。
- `test_unknown_session_is_not_found`（L157-L161）：未知会话快照抛 ServiceError code=NOT_FOUND。

## 依赖与契约
- 依赖 bookfriend.harness.api（HarnessSessionService、ServiceError）与 harness.session（Session、SessionHeader）。
- 依赖 `v1_06_helpers` 的 live_session（seq=2 的会话）与 service_with（构造并注册服务）。
- 契约：快照结构包含 seq 与 projections{key: {key, stateVersion, viewSchema, value}}；补丁同样携带 viewSchema；action 名为 "stream"。

## 风险与边界
- 多数断言依赖 live_session 固定 seq=2 与五投影集合，新增投影或改变初始事件会集中破坏。
- 未覆盖 authorizer 抛异常、patches_since 跨多会话等场景。
- 折叠缓存失效靠重新注册触发，未验证缓存淘汰以外的内存增长行为。
