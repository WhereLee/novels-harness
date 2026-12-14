# tests/test_harness_v1_08b_api.py
- sha256: cbf6a8e3047e6de36864e79686acecaf09c38885989c5aa9b0d93b575902f04b
- category: test
- loc: 458
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖子代理（subagent）HTTP 控制面：列表、prompt（steer/queue）、interrupt 的状态与错误码。
- 覆盖鉴权先于配置检查、跨树目标不可见、写操作需写权限等访问控制语义。
- 覆盖子会话快照与 pages 投影接口、孤儿激活上报、异常映射到 4xx/500。

## 关键实现
- `_env`（L29-L37）：构造 runtime/adapter/persistence，注册 HarnessSessionService（可注入 authorizer），绑定 root 激活并 create_app(service, subagents=control) 返回 TestClient。
- `_start`（L40-L51）：以 SubagentActivationSpec 启动固定 child_id 的子代理，便于在同一 adapter 上预置脚本。
- `test_list_reports_live_and_settled_agents`（L54-L84）：门控文本使子代理停在 running，列表 running=1、limit=8、activationStatus=live；放行后变 inactive/settled/completed。
- `test_prompt_steers_running_child_then_queues_restore`（L87-L139）：delivery=steer 插入 user/message；settle 后 delivery=queue 触发第二 epoch（subagent/end 计 2 次）。
- `test_interrupt_marks_aborted`（L142-L166）：interrupt 返回 {"accepted": True}，激活 stop_reason 与列表 stopReason 均为 aborted。
- `test_prompt_and_interrupt_errors`（L169-L191）：ghost 代理 404 AGENT_NAME_NOT_FOUND、空 message 400 INVALID_ARGS、非法 delivery 400、未知 root 会话 404 NOT_FOUND。
- `test_unconfigured_and_denied`（L194-L213）：未挂 subagents 时 404 NOT_CONFIGURED；authorizer 拒绝时 403 ACCESS_DENIED。
- `test_child_session_is_registered_and_readable`（L216-L241）：子会话快照 projections.subagentRun.stopReason=completed，pages 接口按 keys 过滤返回同一 patche 键。
- `test_tree_authorizer_walks_to_root`（L244-L249）：沿 parent 指针上溯，同树 owner 通过、越树与缺失会话拒绝。
- `test_cross_tree_targets_are_not_found`（L252-L286）：其他 root 下的子代理对当前 root 表现为 404 且未被中断。
- `test_write_requires_write_permission`（L300-L316）：仅 read 权限时列表 200、prompt/interrupt 均 403。
- `test_closing_codes_map_to_409`（L319-L343）：monkeypatch runtime.send_message 抛 SubagentError，ACTIVATION_CLOSING/INPUT_CLOSED 均映射 409。
- `test_unexpected_errors_map_to_500`（L346-L356）：list_view 抛 RuntimeError 得 500 INTERNAL。
- `test_delivery_must_be_an_enum`（L359-L368）：None/0/"later" 一律 400 INVALID_ARGS。
- `test_restored_child_session_is_announced`（L371-L389）：排队消息唤醒恢复的子会话时触发 runtime 会话监听器。
- `test_authorization_precedes_configuration`（L392-L403）：未配置 subagents 且拒绝时返回 403 而非 404。
- `test_recovered_orphan_reports_orphaned`（L406-L458）：手工写入 descriptor/start/turn 事件并平衡 turn 后，recover 返回 1，列表 activationStatus=orphaned、stopReason=aborted（注释标注 R3-2）。

## 依赖与契约
- 被测模块：bookfriend.harness.api（HarnessSessionService/SubagentControlService）、harness.api.fastapi.create_app、harness.api.subagent.tree_authorizer、harness.subagent（SubagentActivationSpec/SubagentError/subagent_registry）、harness.session.SessionHeader。
- 辅助模块：v1_04_helpers.text_script、v1_08_helpers（gated_text/make_env/make_root/wait_until）。
- HTTP 契约：错误体统一为 {"error": {"code": ...}}；TestClient 直连 ASGI，不占端口。

## 风险与边界
- 多处 wait_until 与 threading.Event 门控存在时序依赖，超时即假失败。
- 直接调用 runtime.recover、runtime._settling 等内部接口（部分用例走私有属性），属白盒测试。
- 未覆盖多 root 并发写、配额上限触发（limit=8 仅断言字段值）与 409/500 之外的 5xx 分类。
