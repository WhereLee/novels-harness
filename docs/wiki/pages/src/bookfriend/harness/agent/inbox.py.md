# src/bookfriend/harness/agent/inbox.py
- sha256: a6c3cc32922f0b50806c36cc8de3f0e9602730e1c7955a34d481eb4d4804d922
- category: code
- loc: 321
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现耐久型 agent 收件箱：在会话事件日志之上维护 next-turn / next-step 两个待发消息队列，事件落盘后可重放还原。
- 通过 `agent/inbox/spliced` 事件表达插入/删除，并提供排队、声明领取（claim）、撤回、恢复与清空等门面 API。
- 由 InboxProjection 把事件流折叠成 InboxState，按会话快照做增量缓存。

## 关键实现
- `new_user_message`（L18-L23）：构造带 uuid id 的 user 消息；`_message_id`（L26-L34）强制消息为 dict、id 非空、role=user；`_validate_unique`（L37-L44）保证两队列内 id 不重复。
- `InboxProjection`（L57-L100）：key="inbox"、state_version=1；`agent/inbox/spliced` 交给 `_fold_splice`；`step/start` 清空 pending 声明；`turn/end` 在 reason.kind=="interrupted" 时把 pending 转存为 interrupted，否则清空；`session/end-seed` 仅在 inherited 为真时清空声明。
- `_fold_splice`（L103-L132）：校验目标、start/removedCount 范围与唯一性；被移除消息默认进入 pending 声明，outcome=="canceled" 时改为从 pending/interrupted 中剔除被丢弃 id。
- `AgentInbox.__init__`（L138-L144）：持 Session、RLock、按 seq 缓存 InboxState、claim 监听器与 claim_discarded 标志。
- `_state`（L159-L172）：在 session.lock 内取 snapshot，缓存命中直接用；否则全量重放投影事件。
- `splice`（L190-L234）：负偏移按尾部计并夹取边界、NaN 归 0、删除数夹取；先校验插入消息并预演唯一性，再 append 事件（含 target/start/inserted/removedCount/outcome），同步刷新缓存并返回被移除消息。
- `claim`（L250-L266）：一次性领取全部 next-step，target=="next-turn" 时再领取队首一条；监听器在锁外调用且异常被吞掉；`remove`（L268-L280）按 id 定位删除；`return_claims`（L282-L285）受 claim_discarded 抑制；`restore_interrupted`（L287-L289）回队。
- `_return_claim`（L291-L302）：把声明消息去重后插回 next-turn 队首；`clear`（L304-L312）带 outcome=canceled 清空两队列并置 claim_discarded。

## 依赖与契约
- 依赖 `..session.session.Session`（lock/snapshot/append/header/inherited_event_count）与 `..session.types.SessionEvent`。
- 持久化协议：事件类型 `agent/inbox/spliced`，data 键为 target、start、inserted、removedCount、outcome（"canceled" 表丢弃），折叠逻辑与写入逻辑必须保持对称。
- claim 监听器签名为 (messages: Sequence[dict]) -> None，返回的 remove 闭包用于注销。

## 风险与边界
- 监听器异常被静默吞掉（L262-L265），观察方故障不会回传调用方，也不影响领取结果。
- splice 的缓存刷新直接把 `_cache_seq` 置为 event.seq+1，若外部并发追加事件，依赖下一次 snapshot seq 判定是否重放。
- 消息体只校验 id/role 与可 JSON 化前提，content 结构不受本文件约束，写入非法负载会进入持久日志。
