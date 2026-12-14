# src/bookfriend/harness/llm/sse.py
- sha256: 24234355e3b4ec18973e3348cd07386a0b1d9a1a561f0043bc852a5b53ea568b
- category: code
- loc: 101
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 解析 server-sent events 流，供各 provider 适配器共享。
- 处理增量 UTF-8 解码、BOM、跨 chunk 的 CRLF 分片与大小限制。
- 通过 on_activity 回调向外报告流活动（供空闲看门狗使用）。

## 关键实现
- `SseEvent`（L16-L21）：event/data/id/retry_ms 的冻结记录。
- `parse_event_stream`（L24-L98）：用 `codecs.getincrementaldecoder("utf-8")("replace")` 增量解码，replace 策略容忍非法字节；首次有内容时剥离 BOM；用 `_LINE_BREAK` 匹配 \r\n|\r|\n；若匹配到的 \r 正好位于缓冲末尾则等待下一 chunk（可能是被拆分的 CRLF）；空行作为帧终止，仅在已有 data 行时 yield；data 多行以 \n 拼接，编码后超过 max_frame_bytes（默认 1 MiB）抛 MALFORMED_RESPONSE；冒号开头为注释跳过；字段冒号后单个空格被剥离；event/data/id 直接赋值，retry 仅接受非负数字；每处理一行与每帧结束都触发 activity。

## 依赖与契约
- 依赖 `._errors`（MALFORMED_RESPONSE/LlmError）、codecs、re。
- 契约：未终止的尾部缓冲被有意丢弃（L97-L98 注释），不产生事件；同一时刻只有一个累积中的帧状态。
- 输出协议：SseEvent.data 为合并后的多行数据，id/retry 为该帧最后一个值。

## 风险与边界
- 非 UTF-8 字节被静默替换为 U+FFFD，可能污染正文内容。
- 注释行与未知字段被忽略，不报错。
- retry 字段超出 int 范围时 Python 可处理，但不会被限制上限；未发现其他显式风险。
