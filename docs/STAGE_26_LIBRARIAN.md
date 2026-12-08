# 阶段 26：Librarian v0（手动触发）

- 时间：2026-12-09 02:51:45 +08:00
- 分支：`feat/book-map-redesign`
- 前置：`v0.25-knowledge-substrate`
- 状态：已实现
- 范围：手动 CLI、Journal → 候选 Wiki/阅读先验、来源校验、事实核对、游标
- 不做：自动定时、HTTP API、前端面板、自动 active、自动改全局 prompt

---

## 一、手动触发方式

阶段 26 先做 CLI，不做后台任务。

```bash
PYTHONPATH=src python -m bookfriend.librarian \
  --book 射雕英雄传-20261207190821 \
  --max-entries 12
```

只构建 prompt、不调用模型：

```bash
PYTHONPATH=src python -m bookfriend.librarian \
  --book 射雕英雄传-20261207190821 \
  --dry-run
```

“手动触发”含义：

- 只有执行命令才运行；
- 不随每轮问答运行；
- 不上传时运行；
- 不按定时器运行；
- 不会自动把 candidate 变成 active。

---

## 二、处理流程

```text
读取 librarian.json 的 last_journal_id
→ Journal.since(cursor)
→ 取一批最多 N 条
→ 只保留 ok/ask/refused 且有问题的 turn
→ 按 citation 读取章节上下文
→ 构建 source_ids
→ LLM 抽取候选 Wiki / 候选阅读先验
→ 第二次 LLM 核对 Wiki 事实
→ 写入 candidate
→ 更新游标
```

游标只在一批处理后前进。  
LLM 失败或 JSON 解析失败时，游标不前进，下一次重试同一批。

---

## 三、输入

### Journal

使用阶段 24 的 `journal.jsonl`：

- question / answer_excerpt；
- tool_names；
- citations（chapter/line/title/text）；
- status。

### 原文片段

每个 citation 读取：

```text
line - 3 ～ line + 3
```

最多 7 行，单片段约 1200 字；整批上限 24,000 字。

source id 形如 `S1`、`S2`，只把原文片段交给模型。

### 现有知识

prompt 同时带上：

- 现有 active Wiki digest；
- 当前 active 阅读先验。

用于减少重复抽取。

---

## 四、抽取输出

模型必须输出严格 JSON：

```json
{
  "wiki": [
    {
      "page": "一灯",
      "claim": "使用一阳指",
      "confidence": "high",
      "source_ids": ["S1"]
    }
  ],
  "priors": [
    {
      "content": "这是一本以江湖规矩和师承关系为骨架的武侠小说……",
      "confidence": "medium",
      "evidence_source_ids": ["S1"]
    }
  ],
  "notes": "可选"
}
```

约束：

- Wiki 必须有 source_ids；
- 先验必须有 evidence_source_ids；
- 只写 candidate；
- 不写剧情梗概、人物表、步骤；
- 不新造章节、行号、引文；
- Journal 旧回答不是证据，与原文冲突时以原文为准。

---

## 五、事实核对

只做来源 ID 校验不够：  
“引文存在”不等于“归属正确”。

所以增加第二轮 LLM 核对：

```text
候选 claim + 对应原文
→ supported: true / false / uncertain
→ corrected_claim 可选
```

规则：

- false：丢弃；
- uncertain：保留但降为 `confidence=low`；
- true：保留，若有 corrected_claim 则替换；
- 没有核对结果：丢弃。

### 实测效果

在临时复制的《射雕》书库上跑真实抽取：

```text
processed_entries = 1
wiki_created = 6
priors_created = 2
LLM calls = 2
prompt_tokens = 8,557
completion_tokens = 2,604
cached_tokens = 5,760
```

第一次未加核对器时，模型曾把“王重阳传授先天功与一阳指”写在一起。  
加入核对器后，最终写入的条目是：

> 段皇爷得王重阳传授先天功

保留的一阳指只归段皇爷/一灯，不再归王重阳。

---

## 六、写入规则

### Wiki

- ID：`wiki_<sha1(book_id|page|claim)[:12]>`；
- 不存在：创建 candidate；
- 已存在且 candidate：新增版本；
- active / disputed / archived：跳过，不覆盖；
- 来源必须是本批有效 source id；
- 同一个 page/claim 重复运行不会产生重复条目。

### 阅读先验

- ID：`prior_<sha1(book_id|content)[:12]>`；
- 不存在：创建 candidate；
- 已存在且 candidate：新增版本；
- active / superseded / archived：跳过；
- content 超过 800 字：跳过；
- evidence 为空：跳过。

---

## 七、状态与游标

`knowledge/librarian.json`：

```json
{
  "last_journal_id": "4237157bd679:1",
  "updated_at": "...",
  "runs": [
    {
      "run_id": "...",
      "status": "ok",
      "processed_entries": 1,
      "wiki_created": 6,
      "priors_created": 2,
      "usage": {},
      "warnings": [],
      "error": ""
    }
  ]
}
```

- runs 最多保留 20 条；
- 失败时游标不前进；
- dry-run 不写状态；
- 重复运行是幂等的，Wiki/Prior 使用确定性 ID。

---

## 八、测试

新增 `tests/test_librarian.py`：

- 抽取候选 Wiki / 先验；
- 无新 Journal 时 noop；
- 非法 JSON 重试；
- 未知 source id 跳过；
- dry-run 不调用模型、不写数据；
- 先验超过 800 字跳过；
- 批量处理与 remaining；
- 核对器丢弃无原文支持的 claim；
- 核对器修正错误归属。

全量测试：

```text
138 passed
```

---

## 九、已知限制

1. 阅读先验实际输出可能不到 300 字；本阶段只要求 ≤800 字，不强制最短长度。
2. 先验仍可能举人物名/事件作为例子；风格约束靠 prompt，未做确定性检查。
3. 核对器也是 LLM，不能保证 100% 正确；它只降低错误率。
4. 没有并发运行锁；不要同时启动两个 librarian CLI。
5. 没有 HTTP API 和前端按钮；手动触发目前是 CLI。
6. 没有自动定时；阶段 26 明确不做。
7. Wiki 检索仍是子串/分词，SQLite FTS5 留到阶段 29。
8. 只处理有 citation 的 Journal；没有引用的对话不会生成 Wiki，也不会调用 LLM。
9. 单批最多 12 条、24K 来源文本；超过后 remaining 留给下一次手动运行。

---

## 十、下一步

阶段 27：阅读先验进化选择。

目标：

- 每本书 3 个候选先验；
- 探针问题；
- 无先验 baseline；
- 适应度：正确率 > 引用 > 工具次数 > 延迟 > 长度；
- 只有明显优于 baseline 才晋升；
- 允许“没有先验”；
- 本阶段仍手动触发，不做定时进化。
