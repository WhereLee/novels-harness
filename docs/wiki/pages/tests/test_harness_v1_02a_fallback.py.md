# tests/test_harness_v1_02a_fallback.py
- sha256: 33f753a844b110d96dc96d2377d04a787fdc662e5592145acb1888eeb3d0ed00
- category: test
- loc: 348
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 FallbackExecutor 在多路由（RoutePlan）间的降级判定与帧输出。
- 覆盖"内容已产生即禁止降级"的边界，包括仅含 id 的 ToolCallDelta。
- 覆盖准备阶段失败降级、码白名单、取消时机与 FallbackSchedule 字段完整性。

## 关键实现
- `failure`/`success`（L23-L28）：分别构造 FinishChunk(Error(LlmFailure)) 与 FinishChunk(Stop())。
- `policy`/`plan`（L31-L44）：max_retries=0 的 RetryPolicy；RoutePlan 含 p1/p2，默认允许降级码 {AUTH, SERVER}。
- `test_falls_back_before_any_content`（L47-L82）：p1 首帧即失败后切到 p2，出现 FallbackSchedule，AttemptEnd 依次 failure/success。
- `test_falls_back_when_primary_prepare_fails`（L85-L112）：factory 对 p1 抛 LlmError(NO_ADAPTER)，白名单含该码时仍降级。
- `test_does_not_fall_back_after_content`（L115-L146）：p1 先输出 TextDelta 再失败时不降级，calls 只有 p1。
- `test_id_only_tool_call_delta_blocks_fallback`（L149-L184）：ToolCallDelta(id="call-1", name=None, arguments_delta="") 也视作已产生内容，阻断降级。
- `test_code_outside_allowlist_does_not_fall_back`（L187-L212）：INVALID_REQUEST 不在 {AUTH} 白名单时不降级。
- `test_all_routes_fail_returns_last_failure`（L215-L241）：所有路由都失败时两次 AttemptEnd 均为 failure（由外层取最后一个）。
- `test_cancelled_plan_does_not_start`（L244-L263）：CancelToken 预先取消时 factory 不被调用且帧列表为空。
- `test_cancel_during_retry_wait_does_not_schedule_fallback`（L266-L297）：on_scheduled 回调中取消 token，重试等待期间取消不再安排降级。
- `test_success_does_not_start_fallback`（L300-L324）：主路由成功时只调用 p1。
- `test_fallback_schedule_carries_routes_and_failure`（L327-L348）：FallbackSchedule 的 from_provider=p1、to_provider=p2、failure.code=AUTH。

## 依赖与契约
- 被测模块：bookfriend.harness.llm 中的 FallbackExecutor/FallbackSchedule/RoutePlan/Route/AttemptRun/AttemptEnd/RetryState/RetryPolicy 及块类型（TextDelta/ToolCallDelta/FinishChunk/Stop/Error）。
- 执行器签名契约：stream(plan, factory, policy, state_factory, cancel, on_scheduled=...)。
- 依赖 harness.llm.cancel.CancelToken 控制取消时序。

## 风险与边界
- 全部使用同步迭代器工厂，未覆盖真实适配器与传输层的降级（跨文件组合由 adapters/transport 用例承担）。
- `test_cancel_during_retry_wait` 依赖 1000ms 初始延迟与回调内取消的时序，实现若改为先睡眠后回调会改变语义。
- 未直接断言"最后一个失败"被返回给调用方，仅断言帧序列，具体取值由上层 consumer 决定。
