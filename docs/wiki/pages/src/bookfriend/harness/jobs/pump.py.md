# src/bookfriend/harness/jobs/pump.py
- sha256: e3c051df20d250f5c79517abf3873e311e41247435edcf3b702ae06b70a22cb2
- category: code
- loc: 85
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现注册表持有的拉取泵：按固定节奏把各 `JobOutputSource` 的增量输出搬进环形缓冲。
- 在 job 结算（`is_closed` 为真）后再排空一次即退出，保证副本字节落地。
- 单个输出源抛异常时做失败隔离，避免泵整体卡死导致 job 无法结算。

## 关键实现
- `_SourceState`（L13-L17）：每个源一条游标记录，`cursor`（L16）与 `failed`（L17）可变。
- `Pump.__init__`（L29-L48）：为每个 source 建状态（L39），`poll_ms/1000` 转秒（L40），保存 append/spill 回调与 logger（L41-L44），建 daemon 线程 `harness-jobs-pump`（L46-L48）。
- `start`（L50-L51）/`stop`（L53-L54）/`join`（L56-L58）：`join` 避免自连接线（L57）。
- `_drain`（L60-L76）：按数组顺序遍历；跳过已失败源（L62-L63）；`read(cursor)` 抛异常即标记 failed 并记 warning（L64-L71）；成功后推进游标（L72）、转发 spill 路径（L73）；空文本不再 append（L74-L75）。
- `append` 回调签名 `(text, channel, lossy)`（L76、L35），由注册表注入以写入环形缓冲。
- `_run`（L78-L82）：循环条件为未 stop 且未 closed（L79），每轮 drain 后按间隔等待（L80-L81）；退出后补一次 `_drain`（L82）。

## 依赖与契约
- 仅依赖 `JobOutputSource`（L10）与标准库 logging/threading；不感知 job 状态机细节。
- 与 `jobs/registry.py` 的契约：注册表在作业启动时构造 `Pump(...)`（见 `jobs/registry.py` L275），并注入 `is_closed`、append、spill 三个回调。
- 输出源协议要求 `read(offset)` 返回带 `next_offset`、`text`、`lossy`、`spill_path` 与 `channel` 的对象（对应 `JobSourceRead`/`JobOutputSource`）。
- 本类未在 `jobs/__init__.py` 的 `__all__` 中导出，属包内实现细节。

## 风险与边界
- `poll_ms` 为 0 或负数时 `_stop.wait()` 立即返回，退化为忙循环空转，占用 CPU；构造函数不校验（L40）。
- `_drain` 同步执行 `read`，若某源读阻塞会拖慢其他源；无超时保护。
- 源失败后永久跳过（L62-L63），后续仍在产生的输出会被丢弃且不再重试。
- `stop()` 不唤醒正在 wait 的线程，最坏情况延迟一个 poll 周期才退出（L53-L54）。
