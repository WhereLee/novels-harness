# src/bookfriend/harness/jobs/ring.py
- sha256: abb5ef6389a1e1946c4d5e8906dcecc8fc5cc61cd38068417b184d8b35267725
- category: code
- loc: 100
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现单个任务输出的环形缓冲：按绝对 UTF-8 字节偏移追加，并按容量上限从头部裁剪。
- 支持从任意偏移读取增量块并标记是否发生丢失（lossy）。
- 在容量小于单个块时做 UTF-8 安全截尾。

## 关键实现
- `utf8_tail`（L11-L21）：按字节上限取尾部，向前跳过 0x80 续字节以避免切坏多字节字符，返回（尾部文本, 字节数）。
- `_RingChunk`（L24-L30）：at（绝对起始偏移）、text、bytes、channel、gap_before。
- `OutputRing`（L33-L97）：维护 total、retained_bytes 与 earliest；`append`（L42-L65）空文本返回 False，否则追加块、累加总量并立即 trim，返回 True。
- `trim`（L67-L79）：保留块数大于 1 时从队首丢弃直到不超 cap；若只剩一个块且其字节数超过 cap，则用 utf8_tail 截尾、把 at 前移被丢弃的字节数并置 gap_before=True；最后更新 earliest 为队首 at 或 total。
- `read_from`（L81-L94）：跳过完全落在 from_byte 之前的块，输出 JobChunk 元组；lossy 判定为 from_byte < earliest。
- `snapshot`（L96-L97）：调试用内部块元组。

## 依赖与契约
- 依赖 `.types.JobChunk`。
- 契约：at 为绝对 UTF-8 字节偏移且单调不减；cap 由调用方在每次 append 时传入，可动态变化；lossy 提示消费者存在不可读区间。
- 空文本不被记录，因此 total 不因空 append 前进。

## 风险与边界
- `trim` 中 `earliest` 在空列表时取 total，与语义“最早已保留偏移”空态定义需消费方理解。
- 单块截尾会修改 gap_before 覆盖原有值；块内偏移调整使该块文本不再对应原 at 起始的同一内容。
- list.pop(0) 为 O(n) 头部删除，长输出下裁剪成本随块数增长。
