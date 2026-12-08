# 阶段 29：SQLite 读模型与知识界面

- 时间：2026-12-09 03:38:00 +08:00
- 分支：`feat/book-map-redesign`
- 前置：`v0.28` 能力（评测飞轮）
- 状态：已实现
- 范围：SQLite 读模型、FTS5 检索、知识 API、知识面板、Wiki 启用/归档
- 原则：JSONL 仍是源数据；SQLite 只是可重建的查询层

---

## 一、为什么是读模型

当前写路径仍是：

```text
Journal / Wiki / Priors / Probes → JSONL
```

SQLite 负责：

- 快速列表；
- 状态统计；
- Wiki 全文检索；
- 前端查询。

好处：

- 原文和 JSONL 仍可直接查看、备份；
- SQLite 删掉可以从 JSONL 重建；
- 不需要把现有写入路径整体重写成数据库事务。

---

## 二、表

```text
knowledge/knowledge.db

meta            输入文件 mtime
journal         逐轮记录
wiki_current    当前 Wiki 版本
priors_current  当前先验版本
probes_current  当前探针版本
wiki_fts        Wiki 全文索引
```

`wiki_fts` 使用 FTS5：

```sql
tokenize='trigram'
```

原因：

- 中文没有空格分词；
- trigram 能匹配“一阳指”这类三字查询；
- 两字查询退化为 LIKE；
- 查询失效时自动回退 LIKE。

旧库如果是 unicode61，会自动重建 FTS 表并清空 mtime，触发重索引。

---

## 三、同步

`KnowledgeDB.sync()`：

1. 比较 journal/wiki/priors/probes 的 `st_mtime_ns`；
2. 没变就跳过；
3. 变了就在一个事务里重建当前表；
4. 写入新的 mtime。

`KnowledgeDB.rebuild()` 强制重建。

读接口：

- `overview(book_id)`；
- `list_wiki / search_wiki`；
- `list_priors`；
- `list_probes`。

SQLite 写入使用 WAL；单进程读模型。

---

## 四、API

```text
GET  /api/books/{id}/knowledge/overview
GET  /api/books/{id}/knowledge/wiki?q=&status=
GET  /api/books/{id}/knowledge/priors?status=
GET  /api/books/{id}/knowledge/probes?status=
GET  /api/books/{id}/knowledge/reports

POST /api/books/{id}/knowledge/consolidate
POST /api/books/{id}/knowledge/select-prior
POST /api/books/{id}/knowledge/eval

POST /api/books/{id}/knowledge/wiki/{entry_id}/promote
POST /api/books/{id}/knowledge/wiki/{entry_id}/quarantine
POST /api/books/{id}/knowledge/wiki/{entry_id}/archive
```

手动整理/选择/评测都有并发锁；同一本书同一时间只能跑一个。

---

## 五、知识面板

聊天头部新增“知识”入口，打开右侧知识库：

- 概览：Wiki / 先验 / 探针 / Journal 数量；当前 active 先验；最近选择；最近回归。
- Wiki：列表、搜索、来源、置信度、启用/归档。
- 阅读先验：候选/active 内容、证据数。
- 探针：问题、类型、判定条件、holdout。
- 报告：先验选择和回归评测 JSON。

按钮：

- 整理这本书；
- 评估先验；
- 跑回归。

全部手动触发，不在聊天热路径自动运行。

---

## 六、Wiki 进入聊天

新增工具：

```text
wiki_search(query, limit)
wiki_get(id)
```

规则：

- 只返回 active Wiki；
- Wiki 是导航，不是证据；
- prompt 里列出当前 active 页面名，提示 agent 先搜 Wiki；
- 关键事实仍要 `read_chapter`。

真实验证：

```text
问题：第一次华山论剑时，洪七公的降龙十八掌练成了吗？
工具轨迹：
  stats → wiki_search → search_text → search_text → read_chapter
回答：没有练成，第12章明确写“尚未完全练成”。
```

说明 Wiki 不只存在于面板，已经进入问答工具链。

---

## 七、真实数据结果

《射雕英雄传》当前：

```text
Journal: 2
Wiki: 6 候选，2 active
阅读先验: 2 候选，0 active
探针: 3
最近选择: rejected（没有提高通过数）
最近回归: passed（3/3）
```

已手动启用：

- 降龙十八掌；
- 第一次华山论剑的评价与追述。

未启用条目保留候选，可继续人工审核。

---

## 八、测试

新增 `tests/test_knowledge_db.py`：

- 重建与查询；
- FTS 中文三字检索；
- 状态过滤；
- JSONL 变更后自动同步；
- lists/digests。

新增/扩展 server 测试：

- 知识 overview/wiki/priors/probes/reports；
- Wiki 启用接口；
- 整理/选择/评测动作路由；
- 知识面板 API 数据。

全量测试：

```text
154 passed
```

前端构建：

```text
JS 264.13 kB / gzip 81.89 kB
CSS 23.46 kB / gzip 5.11 kB
```

浏览器：

- 知识面板打开；
- 概览数据正确；
- Wiki 列表、阅读先验、报告可看；
- “整理这本书”动作返回 noop 并刷新；
- console error 0。

---

## 九、已知限制

1. SQLite 是读模型，不是主存储；写路径仍写 JSONL。
2. 没有做数据库迁移版本表；表结构变化靠 FTS 重建和 mtime 触发。
3. FTS trigram 对两字查询走 LIKE。
4. 知识面板动作是同步 HTTP，长任务要等请求返回。
5. 没有自动定时整理/评测。
6. 没有多用户、共享知识、业务反哺；阶段 30 已从计划中移除。
7. judge、Librarian、选择器都依赖 LLM，仍有误差。

---

## 十、当前完成度

已完成的闭环：

```text
对话
→ Journal
→ 手动 Librarian（候选 Wiki / 候选先验）
→ 手动启用 Wiki
→ 聊天 wiki_search
→ 手动选择先验
→ 手动回归评测
→ 知识面板查看
```

这就是当前单机版 harness 的完整知识飞轮。
