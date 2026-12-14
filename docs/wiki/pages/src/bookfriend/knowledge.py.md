# src/bookfriend/knowledge.py
- sha256: b20f8940d638373623aa9a0dcb3c097567947ba40a655be145d495accd1832bd
- category: code
- loc: 907
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义一本书的三类长期知识：Wiki 条目（`WikiEntry`/`WikiStore`）、阅读先验（`PriorVersion`/`PriorStore`）、探针用例（`ProbeCase`/`ProbeStore`）。
- 以只追加 JSONL 为真相存储，按 id 折叠出最新版本，提供创建、候选覆盖、状态机迁移（晋升/隔离/归档/退休）与检索、摘要。
- `KnowledgeStore`（L897-L907）作为门面，把三个存储绑定到同一 root 下的 wiki.jsonl、priors.jsonl、probes.jsonl 与 active_prior.json 指针。

## 关键实现
- 常量（L13-L26）：四组状态集合与字段长度上限（引用 500 字、先验 800 字、证据 id 100 条等）。
- `write_json_atomic`（L92-L110）：临时文件 + fsync + `os.replace` 原子替换，失败时清理临时文件。
- `_JsonlLog`（L113-L188）：按路径注册进程内 RLock（`_state` L50-L62、`_PATH_*` 全局表 L28-L32）；`_load_unlocked`（L147-L155）用 (size, mtime_ns) stamp 检测外部改写并重读；`append_locked`（L171-L181）补尾换行后追加并 fsync。
- `_normalize_sources`（L191-L225）：要求 chapter/start 为正数、end 不小于 start，按 (chapter,start,end) 去重，quote 用 `_clip` 压缩到 500 字。
- `WikiEntry.__post_init__`（L244-L271）：缺省 id 由 uuid 生成、字段裁剪，强制 book_id/page/claim/sources 非空并校验状态与置信度枚举。
- `WikiStore._current_unlocked`（L299-L309）：逐行折叠，同 id 取 version 最大者；`create`（L315-L323）拒绝重复 id 并强制 candidate/version=1。
- `upsert_candidate`（L325-L341）：仅允许 candidate/disputed 条目被覆盖，version+1 且保留 created_at。
- `_transition`（L343-L365）与 `promote/quarantine/archive`（L367-L388）：按 allowed_from 约束状态迁移并写入 status_reason。
- `search`（L405-L434）：多 token AND 过滤，page 命中 +5、claim +3、每条 quote +1，按分数与 updated_at 逆序取 limit。
- `digest`（L436-L476）：取 active 条目按 updated_at 排序，逐行拼 “- page：claim（第 N 章 第 M 行）”，受条目数与字符上限截断。
- `PriorVersion.__post_init__`（L500-L534）：content 规范化后超 800 字直接抛错；fitness 只保留可转 float 的键值。
- `PriorStore.active`（L591-L610）：优先信任 active_prior.json 指针，指针失效再回退到该书 updated_at 最新的 active。
- `PriorStore.promote`（L654-L681）：先把同书其他 active 标为 superseded，再晋升当前并原子写指针。
- `ProbeCase.__post_init__`（L747-L784）：expect 归一仅保留 must_include/must_exclude/min_citations/judge；kind=holdout 时强制 holdout=True。
- `ProbeStore.cases`（L868-L888）：默认过滤 holdout 用例与 kind=holdout，只返回指定状态。

## 依赖与契约
- 仅标准库（json/os/tempfile/threading/uuid/dataclasses/datetime/pathlib），无第三方依赖。
- 持久化契约：JSONL 每行一个完整版本记录；active_prior.json 为 {book_id, prior_id, updated_at} 指针。
- 状态枚举本身是对外契约：WIKI_STATUSES、PRIOR_STATUSES、PROBE_STATUSES、PROBE_KINDS、CONFIDENCE_LEVELS。
- 被 `KnowledgeStore`、`domains/novel/pack.py` 的 wiki 工具与 `prior_selection.py` 的选择流程消费。

## 风险与边界
- 折叠是 O(行数) 全量扫描且无索引，长日志下每次读取都要解析全部行；仅 stamp 变化才复用缓存。
- 锁只覆盖单进程；多进程向同一 JSONL 追加依赖 O_APPEND 的单行原子性，未做跨进程协调。
- 折叠判断用 `>=`（L307、L574、L817），同 version 时后写者生效，版本号冲突不会报错。
- `active` 指针损坏或指向非 active 时静默回退（L594-L610），无告警；`counts` 只统计预置状态键。
- 日志只追加，没有删除或压缩机制，文件随历史版本单调增长。
