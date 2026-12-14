# src/bookfriend/harness/api/controller.py
- sha256: 2dd9c801d128dd198a6dd6740b8115035d8ad263c95febc71a73a2c501f0f31f
- category: code
- loc: 283
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现宿主侧会话服务 HarnessSessionService：持有本进程注册的 Session，向 API 层提供投影快照、增量补丁与修复页。
- 维护会话注册/注销时的订阅关系与监听通知，保证读模型在会话替换后重新同步。
- 提供授权判定与错误模型 ServiceError（NOT_FOUND / PROTOCOL_ERROR / STALE_CURSOR）。

## 关键实现
- `HarnessSessionService.__init__`（L30-L44）：接收 ProjectionRegistry（缺省 default_registry()）与可选 Authorizer；维护会话表、代次、两组监听器、折叠缓存 `_fold_cache` 与按会话的代次 `_cache_epochs`。
- `register`（L46-L65）/`unregister`（L67-L78）：先清缓存并递增 epoch，替换会话时注销旧监听、挂新监听，然后 `_notify` 让已订阅的 mux 流补齐事件（注释 L62-L64）。
- `subscribe`（L80-L93）/`_notify`（L95-L102）：监听器异常被吞掉，单个观察方故障不影响其他监听器。
- `session`（L104-L109）：未知会话抛 ServiceError("NOT_FOUND")；`authorize`（L111-L116）：无 authorizer 时仅 principal=="owner" 放行，否则调用 authorizer(principal, "session:<id>", action)。
- `_views`（L123-L127）：在 session.lock 内取 seq 与 registry.snapshot，保证 seq 与视图一致。
- `snapshot`（L129-L138）：通过 snapshot_contract 输出含 header 记录与全部视图的快照；`patches`（L140-L150）：在当前视角上生成 patch_entries。
- `patches_since`（L152-L238）：拒绝负 after_seq（PROTOCOL_ERROR）与超前游标（STALE_CURSOR）；从折叠缓存（epoch 一致且起始 seq 不晚于 min(after_seq,total)）恢复状态，否则从 init 全量重放至 after_seq；随后每个已提交 seq 产生一帧，只对订阅 key 发出与上次不同的补丁，帧内条目含 key/stateVersion/viewSchema/value；最后在 epoch 未变时回写缓存，且仅当已有缓存起点不晚于 total。
- `read_page`（L240-L265）：返回 repair=True 的单项修复页，包含当前 seq 下全部（或指定 key 的）投影条目。
- `session_ids`（L267-L269）与 `session_list`（L271-L280）：列表按 authorize(read) 过滤后输出 id 与 seq。

## 依赖与契约
- 依赖 `..projection.registry`（ProjectionRegistry、default_registry）、`..session.session.Session`、`.contract`（patch_entries、projection_entries、snapshot_contract、view_schema）。
- 投影契约：每个 projection 需有 key、state_version 与 init/apply/view；patches_since 的一帧对应一个已提交 seq，保证流游标连续。
- Authorizer 签名为 (principal, resource, action) -> bool，resource 形如 "session:<id>"。

## 风险与边界
- 折叠缓存以 (seq, states) 与 epoch 双条件防陈旧写入，但缓存只在 patches_since 中被填充，snapshot/patches 每次仍全量重放。
- 监听器与授权回调的异常处理不对称：监听器异常被吞，authorizer 异常会向上传播未捕获。
- 未知 key 在 read_page/patches_since 中被静默过滤，不报错，调用方需自行核对订阅键。
