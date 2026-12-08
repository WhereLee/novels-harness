# 阶段 25：知识层 Substrate

- 时间：2026-12-09 02:34:29 +08:00
- 分支：`feat/book-map-redesign`
- 前置：`v0.24-journal`
- 状态：已实现
- 范围：Wiki / 阅读先验 / 探针的 JSONL 存储、状态流转、检索接口
- 不做：LLM 抽取、Librarian、进化选择、HTTP API、前端面板

---

## 一、这一阶段做了什么

新增 `src/bookfriend/knowledge.py`，提供：

- `WikiEntry` / `WikiStore`
- `PriorVersion` / `PriorStore`
- `ProbeCase` / `ProbeStore`
- `KnowledgeStore` facade

存储都是 append-only JSONL：

```text
data/library/<book_id>/knowledge/
  wiki.jsonl
  priors.jsonl
  active_prior.json
  probes.jsonl
```

不再引入 SQLite；原文和 Journal 也不动。

---

## 二、Wiki

### 数据结构

```json
{
  "id": "wiki_...",
  "book_id": "射雕英雄传-...",
  "page": "一灯",
  "claim": "使用一阳指",
  "sources": [
    {
      "chapter": 34,
      "start": 115,
      "end": 118,
      "quote": "他当日以一阳指和我的降龙十八掌打成平手",
      "session_id": "4237157bd679",
      "turn": 1
    }
  ],
  "status": "candidate",
  "confidence": "high",
  "created_by": "librarian",
  "version": 1,
  "supersedes": null,
  "status_reason": "",
  "created_at": "...",
  "updated_at": "..."
}
```

### 状态机

```text
candidate → active → disputed → archived
     │          │          │
     └──────────┴──────────┴──→ archived
```

规则：

- 创建时强制 `candidate`；
- `candidate` / `disputed` 可以更新；
- `active` 不能直接改内容，必须先隔离或归档；
- `promote` 只允许从 `candidate` / `disputed`；
- `quarantine` 只允许从 `candidate` / `active`；
- `archive` 可以从任何非归档状态进入；
- 归档是终态。

### 检索

`WikiStore.search(query, status="active", page=None, limit=20)`：

- 默认只搜 active；
- 支持中文短语和空格分词；
- 匹配 page、claim、source quote；
- 页面命中权重 5，claim 命中权重 3，quote 命中权重 1；
- 同分按更新时间倒序。

`WikiStore.digest()`：

- 只输出 active；
- 格式：`- 页面：claim（第 X 章 第 Y 行）`；
- 默认 8 条 / 800 字上限。

---

## 三、阅读先验

### 数据结构

```json
{
  "id": "prior_...",
  "book_id": "射雕英雄传-...",
  "content": "这是一本以江湖规矩、师承关系和家国冲突为骨架的武侠小说……",
  "status": "candidate",
  "parent_id": null,
  "evidence_ids": ["wiki_...", "jrn_..."],
  "fitness": {
    "probe_pass": 0.8,
    "tool_calls": 4.2,
    "latency_ms": 52000
  },
  "status_reason": "",
  "version": 1,
  "created_at": "...",
  "updated_at": "..."
}
```

### 状态机

```text
candidate → active → superseded
     │          │
     └──────────┴──→ archived
```

规则：

- `content` 1～800 字，超出直接报错，不静默截断；
- 每个 book 同时只有一个 active；
- `candidate` 可以修订，版本递增；`active` 不能直接改；
- `promote` 会把旧 active 标为 `superseded`；
- `active_prior.json` 是当前指针；
- 指针丢失或损坏时，会从记录里回退到最新的 active；
- `archive` active 会清空指针。

### 缓存与并发

- 写入 flush + fsync；
- 单进程线程安全；
- 状态变更 append 新版本，不重写历史；
- 指针文件用临时文件 + `os.replace` 原子写入。

---

## 四、探针

### 数据结构

```json
{
  "id": "probe_...",
  "book_id": "射雕英雄传-...",
  "question": "第一次华山论剑时，一灯用的是什么功夫？",
  "kind": "failure",
  "checks": ["citation", "attribution"],
  "holdout": false,
  "status": "active",
  "created_at": "...",
  "updated_at": "..."
}
```

### 规则

- `kind`：
  - `real`
  - `failure`
  - `genre_trap`
  - `holdout`
- `kind=holdout` 自动设置 `holdout=true`；
- `cases(include_holdout=false)` 默认不返回 holdout；
- 支持 `retire` / `restore`；
- 状态：`active` / `retired`。

---

## 五、存储与并发

- append-only JSONL；
- 单进程 per-path `RLock`；
- 写入 flush + fsync；
- 文件尾部半行会先补 newline，再追加；
- 读取时跳过损坏行；
- 记录在内存中缓存，避免每次重读文件；
- 状态变更通过追加新版本实现，保留完整历史；
- 全部数据可从 JSONL 重建，不需要数据库。

---

## 六、验证

新增 `tests/test_knowledge.py`：

- Wiki 创建、晋升、检索；
- Wiki 更新 candidate，保护 active；
- Wiki 隔离、归档、digest；
- Wiki 损坏行跳过；
- Wiki 并发创建；
- Prior 创建、晋升、旧版本 superseded；
- Prior candidate 修订，active 保护；
- Prior 800 字上限；
- Prior archive 清空指针；
- Prior 指针丢失回退；
- Probe holdout 过滤；
- Probe retire/restore；
- KnowledgeStore facade。

全量测试：

```text
128 passed
```

前端构建通过；本阶段无前端改动。

---

## 七、已知限制

1. Wiki 检索是子串/分词匹配，不是 FTS5；等 SQLite 阶段再升级。
2. 状态折叠是 O(n) 扫描 JSONL；当前数据量小，后续 SQLite 解决。
3. 单进程锁；不设计多进程写入。
4. 没有 HTTP API；阶段 26 的 Librarian 会直接调用 Python store。
5. 没有 eval_runs 存储；阶段 28 评测飞轮再加。
6. 没有 Wiki 删除；只归档。需要物理删除时再设计迁移。
7. 没有先验候选自动生成；本阶段只提供存储和状态机。

---

## 八、下一步

阶段 26：Librarian v0（手动触发）。

目标：

- 读 Journal + 原文；
- 产出候选 Wiki / 候选先验；
- 带来源、置信度、冲突状态；
- 只写 candidate，不自动 active；
- 不自动定时，不接前端。

阶段的 Journal 是输入，Wiki/Prior/Probe 是输出；本阶段已经把输出容器准备好。
