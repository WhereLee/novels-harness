# 阶段 24：Journal + 压缩交接

- 时间：2026-12-09 02:04:03 +08:00
- 分支：`feat/book-map-redesign`
- 前置：`v0.23-context`（token 预算、自动/手动压缩）
- 状态：已实现；待最终提交与验证
- 关联：
  - `docs/ROADMAP.md`
  - `docs/KNOWLEDGE_EVOLUTION_20261209-015317.md`

---

## 一、为什么先做这个

上一版代码已经解决：

- token 预算；
- 自动压缩；
- 手动压缩；
- 上下文面板；
- 压缩前后 token 可见。

但还没有解决：

> **压缩掉的内容，之后怎么找回。**

现在压缩摘要只存在于当前 session 的 history 里；没有结构化的 Journal，没有锚点，没有可复用的记忆层。

阶段 24 只补这一条最窄的缝：

```text
每轮写 Journal
→ 压缩时把锚点写进摘要
→ 压缩后仍能按锚点回原文
```

不做 Wiki，不做 LLM 抽取，不做阅读先验，不做新 UI。

---

## 二、阶段目标

### 必须做到

1. 每轮问答结束后写一条结构化 Journal；
2. Journal 不依赖模型调用，不增加回答延迟；
3. 压缩摘要包含被压掉内容的记忆锚点；
4. 压缩后可以通过锚点回到章节/行号；
5. 原始 session 不删除；
6. 旧测试全部通过。

### 明确不做

- 不调用 LLM 抽取 Wiki；
- 不做 Librarian；
- 不做阅读先验；
- 不做进化选择；
- 不做知识面板；
- 不做定时任务；
- 不迁移 SQLite；
- 不把完整 Journal 塞进模型上下文。

---

## 三、代码改动范围

### 1. `BookRecord.knowledge_root`

文件：`src/bookfriend/library.py`

新增属性：

```python
@property
def knowledge_root(self) -> Path:
    return self.root / "knowledge"
```

目录：

```text
data/library/<book_id>/knowledge/
  journal.jsonl
```

### 2. 新增 `src/bookfriend/journal.py`

数据类：

```python
@dataclass
class JournalEntry:
    id: str
    book_id: str
    session_id: str
    turn: int
    status: str
    question: str
    answer_excerpt: str = ""
    tool_names: list[str] = field(default_factory=list)
    citations: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=_now)
```

存储：

```python
class JournalStore:
    def __init__(self, path: Path): ...
    def append(self, entry: JournalEntry) -> bool: ...
    def entries(self, session_id: str | None = None) -> list[JournalEntry]: ...
    def digest(self, session_id: str, *, limit: int = 8) -> list[str]: ...
```

规则：

- `append` 幂等：同一 `id` 不重复写；
- `entries` 按文件顺序返回；
- `digest` 只取最近 N 条，输出短锚点；
- 空 Journal 返回空列表；
- 损坏的 JSONL 行跳过，不阻塞服务。

### 3. Journal 写入路径

文件：`src/bookfriend/server.py`

在 `store.append(result)` 之后写 Journal。

字段来源：

- `book_id`：`record.id`
- `session_id`：`meta.id`
- `turn`：`len(store.turns())`
- `status`：`result.status`
- `question`：`result.question`
- `answer_excerpt`：`result.answer[:500]`
- `tool_names`：`result.tool_trace` 中的工具名
- `citations`：复用 `_citations_from_trace(record, result.tool_trace)`
- `created_at`：UTC ISO

只记引用定位，不记完整原文。

### 4. Journal 读取接口（可选但建议）

新增：

```text
GET /api/sessions/{session_id}/journal
```

返回：

```json
{
  "entries": [...],
  "digest": ["- 第 34 章 115 行：..."],
  "count": 12
}
```

只读，不做 UI，用于验证和后续调试。

### 5. Agent 接收记忆锚点

文件：`src/bookfriend/agent.py`

`run_question` 新增可选参数：

```python
memory_anchors: list[str] | None = None
```

传递给 `_maybe_compact`。

`_maybe_compact`：

- 新增 `memory_anchors`；
- 只有真正发生压缩时，才把锚点写进摘要消息；
- 摘要格式：

```text
[早期对话摘要，自动压缩；具体原文可用工具重查]
<summary>

[记忆锚点]
- 第 34 章 115 行：一灯一阳指
- 第 17 章 331 行：华山论剑
```

`compact_history` 也接受同样参数，供手动压缩使用。

### 6. Server 构建锚点

在 `send_message` 调用 agent 前：

```python
journal = JournalStore(record.knowledge_root / "journal.jsonl")
anchors = journal.digest(meta.id, limit=8)
```

传给：

```python
agent.run_question(..., memory_anchors=anchors)
```

手动压缩：

```python
agent.compact_history(history, force=True, memory_anchors=anchors)
```

### 7. 锚点格式

建议：

```text
- 第 34 章 115 行：段皇爷以一阳指……
```

或：

```text
- 第 34 章 115 行：华山论剑 / 一阳指
```

要求：

- 只保留章节、行号、短标签；
- 单条不超过 80 字；
- 最多 8 条；
- 总长度不超过 800 字；
- 没有引用的 turn 不强行造锚点。

---

## 四、测试计划

### 新增 `tests/test_journal.py`

- 写入一条 Journal；
- 读取顺序正确；
- 同一 ID 重复写入不重复；
- `digest` 只取最近 N 条；
- 损坏行被跳过；
- 空 Journal 返回空。

### 扩展 `tests/test_compaction.py`

- `_maybe_compact` 传入锚点后，摘要包含 `[记忆锚点]`；
- 没有压缩时不写锚点；
- 锚点不会替代 summary；
- 原 history 不删除。

### 扩展 `tests/test_server.py`

- 假 agent 完成一轮后，Journal 文件存在；
- Journal 包含 question、tool_names、citations；
- `GET /api/sessions/{id}/journal` 返回条目；
- 原有 SSE、会话、手动压缩测试不回归。

### 回归

- `python -m pytest -q` 全绿；
- `npm run build` 通过；
- 浏览器 console error 0（本阶段无 UI 改动，做一次回归即可）。

---

## 五、验收标准

- 一轮真实问答后，`knowledge/journal.jsonl` 有记录；
- 记录包含章节/行号引用，不包含整段原文；
- 模拟低阈值压缩后，摘要包含记忆锚点；
- 压缩后原始 session 仍完整；
- 没有新增模型调用；
- 对话延迟没有明显增加；
- 107 + 新增测试全部通过。

---

## 六、实施顺序

1. `BookRecord.knowledge_root`；
2. `journal.py` + 单元测试；
3. server 写入 Journal；
4. journal 读取接口；
5. agent 接收 `memory_anchors`；
6. `_maybe_compact` / `compact_history` 写入锚点；
7. server 传入 digest；
8. 扩展测试；
9. 真实会话验证；
10. 更新文档、commit、push。

---

## 七、风险与护栏

| 风险 | 处理 |
|---|---|
| Journal 拖慢回答 | 只追加 JSONL，不调用模型 |
| Journal 重复写入 | 用 `session_id:turn` 作为幂等 ID |
| Journal 无限增长 | 只追加；后续阶段再做归档/索引 |
| 锚点太长 | 最多 8 条，每条 ≤ 80 字 |
| 锚点错误 | 锚点只是定位，不替代 `read_chapter` |
| 压缩摘要变得更长 | 锚点总长度硬上限；超了就截断 |
| 损坏文件 | 解析失败跳过该行，不阻塞 |

---

## 八、实施结果

已落代码：

- `src/bookfriend/journal.py`
  - 单进程线程安全；
  - append-only JSONL；
  - 写入后 flush + fsync；
  - 幂等 ID；
  - 损坏行跳过；
  - 内存缓存；
  - digest 锚点。
- `src/bookfriend/library.py`
  - `BookRecord.knowledge_root`。
- `src/bookfriend/server.py`
  - 每轮写 Journal；
  - `GET /api/sessions/{id}/journal`；
  - 自动/手动压缩传入 Journal 锚点；
  - 删除会话时同步清理该会话的 Journal 条目；
  - 旧 session 在发送消息/读取 Journal 时自动回填。
- `src/bookfriend/agent.py`
  - `memory_anchors` 参数；
  - 按“被压缩掉的 user 问题”精确匹配锚点；
  - 只有发生压缩时才追加 `[记忆锚点]`；
  - 锚点长度硬上限（8 条 / 800 字）。

验证：

- 单元测试：Journal 增删查、幂等、digest、按问题分组锚点、损坏行、并发写入、删除会话；
- 压缩测试：摘要包含锚点，且只包含被压缩问题的锚点；
- server 测试：一轮问答后 Journal 可读，旧 turn 回填，删除会话时 Journal 清理；
- 真实临时书问答：Journal 写入成功，引用和 digest 正确；
- 现有《射雕》会话的 2 轮历史已回填为 Journal；
- 全量测试：117 passed。

## 九、阶段 25 以后

阶段 24 完成后，再按顺序：

```text
25  知识层 substrate：Wiki / 先验 / 探针存储
26  Librarian：手动触发候选抽取
27  阅读先验进化选择（含 pilot）
28  评测飞轮
29  SQLite
```

阶段 24 的 Journal 是阶段 25/26 的原料；  
先让数据流起来，再抽象存储。
