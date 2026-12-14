# tests/test_harness_v1_09a_ring.py
- sha256: cb32c6be5372d3d7fbb7ba6c705020581a24761ebe47ef31f0e0aeba150572fd
- category: test
- loc: 66
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖作业输出环形缓冲 OutputRing 的追加、按字节偏移读取、裁剪与缺口标记。
- 验证 utf8_tail 保证按整字符截断。
- 验证超长单块被替换为 UTF-8 尾段并标记 gap_before。

## 关键实现
- `test_utf8_tail_keeps_whole_characters`（L6-L16）：文本"汉a"在限额 2、3 时只保留 "a"（size=1），限额 4 时保留 "汉a"（size=4），证明不会切半个汉字。
- `test_append_tracks_absolute_byte_offsets`（L19-L30）：追加 "ab" 返回 True、追加空串返回 False、追加"汉"后 total=5；read_from(0) 得到 at 为 [0,2] 的两块，文本 ["ab","汉"]，lossy 为 False，earliest 为 0。
- `test_trim_drops_oldest_whole_chunks_and_marks_gap`（L33-L42）：trim(8) 后仅剩 bbbb、cccc，earliest 为 4；从 0 读 lossy 为 True，从 4 读 lossy 为 False，说明缺口只在跨过起点时报告。
- `test_single_oversized_chunk_keeps_utf8_tail_with_gap`（L45-L56）：cap=5 追加四个汉字后单块文本为"汉"、at=9、gap_before 为 True、total=12（累计字节数不被裁剪影响），从 9 读无缺口。
- `test_read_from_filters_chunks_ending_before_offset`（L59-L66）：read_from(3) 只返回 def，read_from(6) 返回空元组。

## 依赖与契约
- 被测模块：bookfriend.harness.jobs.ring 的 OutputRing 与 utf8_tail。
- 语义契约：at 为块的绝对字节起点；total 为累计写入字节数；earliest 为当前可读起点；read_from 返回 (chunks, lossy)。
- 无 fixture、网络或磁盘依赖。

## 风险与边界
- 断言硬编码字节偏移（0/2/4/9/12）与中文 UTF-8 三字节长度，编码假设改变即失败。
- 未覆盖多块淘汰后再次追加、跨块 UTF-8 边界切分等组合。
- 未验证环形缓冲的容量上限与 trim 后的内存回收行为。
