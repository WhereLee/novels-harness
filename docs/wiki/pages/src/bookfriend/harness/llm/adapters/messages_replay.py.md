# src/bookfriend/harness/llm/adapters/messages_replay.py
- sha256: fb3999ff7730b55ae3c56cdff295dd227d624387e1c98957e3463270cdc969d5
- category: code
- loc: 132
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义 Anthropic Messages 适配器的 thinking/重放（replay）元数据格式。
- 生成重放信封（ReplayEnvelope）并在回放时校验与目标路由、内容块严格对齐。
- 校验失败时通过 on_degrade 回调报告降级原因并返回 None。

## 关键实现
- `REPLAY_KIND`（L10）为 "anthropic-messages"，`REPLAY_VERSION`（L11）为 1。
- `MessagesReplayBlock`（L14-L29）：type 仅允许 text/reasoning/tool-call，signature 须为 str 或 None；to_record 输出 type 与可选 signature。
- `make_replay_envelope`（L32-L50）：response 记录 kind/version/provider/model 与可选 stopReason；blocks 由各块 to_record 组成。
- `read_replay`（L53-L118）：校验 message.source 有 replay_state 且 provider/model 与目标一致；envelope 与 response 须为 Mapping；kind、version（严格 int 相等）、provider、model 全部匹配；blocks 须为 list/tuple 且数量等于 content 数；逐块要求 type 与对应内容块一致且属于三类；signature 仅允许出现在 reasoning 块；任何不一致调用 `_degrade` 并返回 None。
- `_degrade`（L121-L123）：可选回调上报原因。

## 依赖与契约
- 依赖 `..types` 的 AssistantMessage、ReplayEnvelope。
- 契约：replay blocks 与 message.content 索引一一对应；source.provider/source.model 决定重放是否可用。
- 由 Anthropic Messages 适配器在发送请求时读取并回填 thinking 签名（本文件只提供格式层）。

## 风险与边界
- 版本比较使用 `type(version) is not int`，bool 会被拒绝，但 numpy 等整型也会被拒绝。
- 路由不匹配即降级，跨路由重放能力被刻意关闭。
- 降级回调异常未捕获，会直接向上冒泡。
