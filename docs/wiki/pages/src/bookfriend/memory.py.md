# src/bookfriend/memory.py
- sha256: d491322eb08eb6ce8b7640f1d6955c55508c9382c011ed972ed715f380ff2064
- category: code
- loc: 151
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供书的导航卡片（章节卡、人物卡、场景卡）加载与查询，明确“卡片只作导航、原文才是证据”。
- 从 root 目录读取 chapter_map.json、characters.json、scenes.json 三个 JSON 列表。
- 按查询词打分过滤并按类型输出裁剪后的结果字段。

## 关键实现
- `_QUERY_SPLIT`（L8）：按空白、中英文标点与括号等拆分查询词。
- `BookMemory.__init__`（L14-L18）：加载三份卡片文件；`_load`（L20-L30）对文件缺失、读取失败或 JSON 解析失败、非列表均返回空列表，并只保留 dict 元素。
- `query`（L32-L69）：kind 转小写；limit 夹在 1..40；chapters/characters(character)/scenes(scene) 走各自过滤器并附固定中文 note；未知 kind 返回 all 概览（三类计数与前 limit 个人物名/别名）。
- `_terms`（L71-L77）：过滤长度 ≥2 的词项。
- `_score`（L79-L101）：完整 query 命中标题/摘要/关键词/别名加 10 分，每个 term 命中加 1，关键词或别名出现在 query 中加 3。
- `_filter_rows`（L103-L119）：空查询直接截断；否则按 (分数, 原始顺序) 排序取前 limit，分数为 0 的条目被丢弃。
- `_filter_chapters`/`_filter_characters`/`_filter_scenes`（L121-L151）：投影出各自展示字段（seq/title/summary、name/aliases/first_chapter/key_chapters/description、title/chapters/summary）。

## 依赖与契约
- 仅依赖 json、re、pathlib、typing。
- 数据契约：卡片文件为 JSON 数组，元素含 title/name、summary/description、keywords、aliases 等键；缺失键以 None 或空列表输出。
- 查询结果统一为 {kind, query, results, note} 或 all 概览形态。

## 风险与边界
- 空查询会返回全部前 limit 条，可能把导航卡误当检索结果使用。
- 分数为 0 的条目不返回，用户以无关词查询时结果为空而非全量。
- `_load` 每次实例化全量读入，无缓存失效机制，卡片更新需重建实例。
