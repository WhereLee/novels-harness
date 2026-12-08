# 知识层与阅读先验：进化选择设计

- 时间：2026-12-09 01:53:17 +08:00
- 分支：`feat/book-map-redesign`
- 状态：逻辑层设计；不改运行时，不接 LLM，不做定时任务
- 前置：`v0.23-context`（650K token 预算、自动/手动压缩）
- 关联：`docs/ROADMAP.md`

---

## 一、这份文档解决什么

把最近几轮讨论收敛成一个可实现的方案：

- 小抄和“阅读先验”的区别；
- Wiki、阅读先验、Journal、评测集各自是什么；
- “进化选择”怎么选；
- 压缩后为什么还能记住；
- 数据模型、状态机、接口和分阶段计划；
- 哪些东西现在不做，留给后面的业务反哺。

本轮只做到**逻辑层技术设计**： schema、状态、接口、选择算法、验收标准。  
不写运行时实现，不接主 Agent，不创建后台任务。

---

## 二、最近结论整理

### 已确认

1. 第一阶段已完成：token 预算、自动压缩、手动压缩、上下文面板。
2. 记忆要分层，不能混成一个“book_memory”。
3. 用户记忆和书内记忆分开：
   - 用户记忆：跨书偏好、表达习惯、讨论边界；
   - 书内记忆：这本书本身的知识和读法。
4. 不再用“Playbook / 策略档案”这个概念。
   - 它会变成规则集，越写越长，束缚模型。
5. 改用“阅读先验 / 书感”：
   - 几百字；
   - 指向性，不概括剧情；
   - 阅读中逐渐出现；
   - 与原文冲突时以原文为准。
6. Wiki 和阅读先验分开：
   - Wiki 厚，存事实，检索用；
   - 阅读先验薄，存读法，注入用。
7. 飞轮不是一件事，是几条闭环：
   - 知识飞轮：对话 → Journal → 候选 Wiki → 核对 → Wiki；
   - 策略飞轮：trace/失败 → 候选先验 → 探针 → 晋升；
   - 评测飞轮：失败样本 → 回归集 → 发布门禁。
8. 进化选择的核心是：
   - 变异、选择、保留、淘汰；
   - 生成和选择分开；
   - 不要求一次归纳正确。
9. 压缩只压缩对话上下文，不压缩 Journal、Wiki、阅读先验。
10. 业务反哺后续再展开，本轮不设计。

### 明确不做

- 不做读者状态类记忆；
- 不做上传时全书小抄；
- 不做全书人物百科；
- 不做自动重写全局系统 prompt；
- 不做实时进化；
- 不把 Wiki 全量塞进上下文；
- 不把用户纠正自动当成事实；
- 不把共享 Wiki 和用户私有记忆混在一起。

---

## 三、五个产物

| 产物 | 厚度 | 是否进上下文 | 作用 |
|---|---|---|---|
| Journal | 原始、逐轮 | 否 | 抽取原料 |
| Wiki | 厚、可增长 | 只通过检索 | 书内事实 |
| 阅读先验 | 薄、300～600 字 | 是，作为假设 | 读法/注意力 |
| 用户记忆 | 薄、跨书 | 是，少量 | 表达偏好 |
| 评测集 | 内部 | 否 | 质量门禁 |

### 1. Journal

每轮结束追加一条便宜记录，不调用模型。

作用：

- 给后台抽取 Agent 提供原料；
- 压缩后仍可回看；
- 不依赖当前上下文窗口；
- 不做全文摘要。

### 2. Wiki

按书组织的知识档案。

不是剧情概括，而是可检索条目：

- 人物、别名、关系；
- 武功、术语、门派；
- 关键场景、章节线索；
- 易混淆事实；
- 已核对结论。

每条必须有来源；默认只通过工具检索，不直接注入。

### 3. 阅读先验

几百字的“这本书该怎么读”。

不写剧情，不写人物表，不写步骤，不写章节清单。

只回答：

- 这个世界靠什么逻辑运转；
- 什么算解释/证据；
- 通用阅读者最容易拿什么框架套错；
- 哪些注意力分配更有效。

### 4. 用户记忆

跨书、私有。

只存：

- 表达偏好；
- 讨论习惯；
- 回答长度/语气偏好；
- 明确的边界。

不存书内事实，不存读者状态。

### 5. 评测集

按书维护的探针问题：

- 真实问题；
- 已知失败；
- 跨类型陷阱；
- holdout。

用于选择阅读先验、验证 Wiki 改动、做回归门禁。

---

## 四、阅读先验：定义与边界

### 1. 它是什么

> 小抄是“书里有什么”，阅读先验是“这本书该怎么读”。

它是**注意力压缩**，不是内容压缩。

### 2. 它不是什么

- 不是剧情梗概；
- 不是人物表；
- 不是章节摘要；
- 不是操作步骤；
- 不是规则清单；
- 不是每道题的答题模板。

### 3. 长度与结构

硬上限：300～600 字，最多不超过 800 字。

建议 4～5 个槽位：

1. 世界逻辑：什么驱动事件；
2. 冲突轴：什么冲突重要；
3. 解释框架：什么算解释/证据；
4. 易误判：不要拿什么框架套；
5. 注意力：哪里值得慢下来。

### 4. 三个示例

#### 射雕

> 这是一本以江湖规矩、师承关系和家国冲突为骨架的武侠小说，不是历史考据。人物行为更多由侠义、师门恩义和武功谱系驱动；武功归属和论剑旧事里代称密集，遇到“他/此人”要先读前后文。不要用朝堂权谋或史料逻辑作为主要解释框架。

#### 斗破

> 这是一本以斗气等级、异火、宗门和资源争夺为骨架的玄幻升级流小说，不是武侠。人物行为更多由实力差距、家族/宗门利益和成长目标驱动；不要把内力、江湖道义或师承恩怨当成主要框架。

#### 霸道总裁

> 这是一本以身份差、关系张力和情绪误会为骨架的都市情感小说，不是商战纪实。人物行为更多由情感需求、面子、权力关系和误会推动；不要用法律程序、商业尽调或现实职场逻辑要求它。

这三段都不是“书里发生了什么”，而是“别拿什么框架来套，该注意什么”。

### 5. 注入方式

```text
[阅读先验，仅用于选择注意点；与原文冲突时以原文为准]
<300～600 字>
```

它是假设，不是事实；不参与引用，不替代 `read_chapter`。

### 6. 版本与缓存

- 阅读先验进入系统提示前缀；
- 变更会导致一次前缀缓存 miss；
- 因此**按 session 固定先验版本**；
- 只在新会话或手动压缩后切换新版本；
- 不在流式回答中途换先验。

---

## 五、进化选择

### 1. 映射

| 进化概念 | 项目对应 |
|---|---|
| 基因 | 一条阅读先验 / 一条 Wiki 断言 |
| 变异 | 编辑 Agent 生成候选，或用户纠正 |
| 选择 | 探针问题 + 真实问题 + 成本指标 |
| 遗传 | 版本、lineage、跨书复用 |
| 灭绝 | 长期无贡献或出错的条目归档 |
| 物种 | 每本书、每种类型有自己的先验 |
| 生态位 | 不同问题类型需要不同读法 |
| 红皇后 | 评测集随失败样本更新 |
| 免疫系统 | 冲突检测、错误纠正隔离 |
| 化石 | 旧版本保留，可审计、可回滚 |

### 2. 种群

每本书维护 3 个候选先验，不做大种群。

- 候选 A：偏世界逻辑；
- 候选 B：偏易误判；
- 候选 C：偏注意力分配。

每个候选必须满足长度和内容约束。

### 3. 探针

每本书 8～10 个探针：

- 3 个真实用户问题；
- 2 个已知失败或用户纠正；
- 2 个跨类型陷阱；
- 2 个 holdout 问题。

跨类型陷阱是重点：  
不是考“书感写得多全”，而是考“它有没有阻止模型拿错框架”。

### 4. 适应度

按优先级，不做单一总分：

1. 事实/引用正确率（硬门槛）；
2. 归因和指代是否正确；
3. 工具调用次数；
4. 回答时间；
5. 先验长度（同分时更短者胜）。

长度惩罚必须存在，否则先验会越长越像小抄。

### 5. 选择

- 第一名：晋升为当前先验；
- 第二名：留在候选池；
- 其他：归档，记录失败原因；
- 如果都不比“无先验”好，就保持无先验。

**允许没有先验。** 坏先验比没有先验更糟。

### 6. 变异

下一轮从三个来源生成：

- 当前最优先验；
- 用户纠正；
- 新 Journal / Wiki 条目。

每次重写，不追加。

### 7. 灭绝

连续两代没有提升，或出现明显误导的句子，移出当前注入版本。  
旧版本保留，不删除历史。

### 8. 归纳提示草案

编辑 Agent 不写书评，也不写剧情梗概。提示词只要求它回答：

```text
你不是在总结这本书。
请只回答：一个只掌握通用阅读框架的 agent 来读这本书，
最容易在哪些地方误判？哪些注意力分配会显著提高效率？

输出 3～5 条，每条不超过 60 字。
不要写人物名、具体情节、章节号、步骤。
不要写“这本书讲了什么”。
```

Critic 再删一轮：

```text
删除以下句子：
1. 换成同类型任何一本书也成立；
2. 具体人物、情节、章节号；
3. 不能改变搜索或阅读注意力；
4. 没有至少 3 处文本或 2 次对话失败支持。

剩下的改写成 300～600 字，重写，不追加。
```

### 9. 用户纠正

用户纠正是“定向变异”，不是自动真理。

```text
用户纠正 → 候选变异 → 回原文核对 → 进入候选 → 评测
```

### 10. 评测防过拟合

- 保留 holdout，不参与选择；
- 定期换题；
- 用真实新问题补充；
- 不只优化已知失败；
- 观察是否牺牲了其他类型的问题。

---

## 六、压缩后为什么还能记住

### 1. 原始记录不删

Session JSONL 是 append-only。  
压缩只影响发给模型的上下文，不删除 turn。

### 2. 每轮写 Journal

```text
turn end → journal.append(...)
```

Journal 在磁盘上，与上下文窗口无关。

### 3. 压缩前 Flush

压缩触发时：

1. 确保被压缩的 turn 已进 Journal；
2. 摘要写入记忆锚点；
3. 摘要只做索引，不做数据库。

示例：

```text
讨论过一灯武功（memory: 一灯#v2）
洪七公论剑回忆（memory: 华山论剑#v1）
```

### 4. 压缩后 Rehydrate

压缩后注入：

- 当前 session 固定的阅读先验；
- 少量相关 Wiki digest；
- 用户偏好。

完整 Wiki 通过工具取：

```text
wiki_search("一灯 一阳指")
wiki_get("一灯#v2")
read_chapter(34, 105, 145)
```

### 5. 结论

> 摘要负责叙事连续，Wiki 负责事实连续，阅读先验负责策略连续。

压缩不会压掉这三样，因为它们不在对话上下文里。

---

## 七、技术实现逻辑

### 1. 存储布局

```text
data/library/<book_id>/knowledge/
  journal.jsonl          # 逐轮记录，append-only
  wiki.jsonl             # Wiki 版本/状态，append-only
  priors.jsonl           # 阅读先验版本，append-only
  active_prior.json      # 当前先验指针
  probes.jsonl           # 探针问题
  eval_runs.jsonl        # 选择/回归结果
  cursors.json           # 抽取游标

data/users/<user_id>/
  memory.jsonl           # 跨书用户记忆
```

数据流：

```text
每轮对话
  └─ Journal.append
        │
        ├─ Librarian（离线/手动）
        │     ├─ 候选 Wiki → 核对 → active Wiki
        │     └─ 候选先验 → 探针 → active 先验
        │
        └─ 压缩交接
              ├─ 摘要记忆锚点
              └─ 压缩后注入 active 先验 + Wiki digest

回答时
  ├─ system prompt
  ├─ 用户记忆
  ├─ 阅读先验（薄）
  ├─ 对话历史（可压缩）
  └─ tools: wiki_search / wiki_get / read_chapter
```

单机阶段：

```text
user_id = "local"
```

多用户时：

- 用户记忆按 `user_id` 隔离；
- Wiki 按 `book_id`（未来可加 `tenant_id`）共享；
- 用户纠正先进入私有候选队列，不直接写共享 Wiki。

### 2. Journal 记录

```json
{
  "id": "jrn_01H...",
  "book_id": "射雕英雄传-...",
  "session_id": "4237157bd679",
  "turn": 12,
  "question": "第一次华山论剑各人用什么功夫",
  "answer_excerpt": "……",
  "tool_names": ["search_text", "read_chapter"],
  "citations": [{"chapter": 34, "line": 115}],
  "corrections": ["一灯用一阳指，不是王重阳"],
  "open_threads": ["王重阳论剑时具体招式未点名"],
  "created_at": "2026-12-09T01:53:17+08:00"
}
```

不存完整回答；完整回答在 session log 里。Journal 是索引。

### 3. Wiki 条目

```json
{
  "id": "wiki_01H...",
  "book_id": "射雕英雄传-...",
  "page": "一灯",
  "claim": "使用一阳指",
  "status": "candidate",
  "confidence": "high",
  "sources": [
    {
      "chapter": 34,
      "start": 115,
      "end": 118,
      "quote": "他当日以一阳指和我的降龙十八掌……"
    }
  ],
  "created_by": "librarian",
  "version": 1,
  "supersedes": null,
  "created_at": "2026-12-09T01:53:17+08:00",
  "updated_at": "2026-12-09T01:53:17+08:00"
}
```

### 4. 阅读先验版本

```json
{
  "id": "prior_01H...",
  "book_id": "射雕英雄传-...",
  "content": "这是一本以江湖规矩……",
  "status": "candidate",
  "parent_id": "prior_01G...",
  "evidence_ids": ["wiki_01H...", "jrn_01H..."],
  "fitness": {
    "probe_pass": 0.8,
    "tool_calls": 4.2,
    "latency_ms": 52000,
    "length": 420
  },
  "created_at": "2026-12-09T01:53:17+08:00"
}
```

`active_prior.json` 只存当前指针：

```json
{
  "book_id": "射雕英雄传-...",
  "prior_id": "prior_01H...",
  "updated_at": "2026-12-09T01:53:17+08:00"
}
```

### 5. 探针

```json
{
  "id": "probe_01H...",
  "book_id": "射雕英雄传-...",
  "question": "第一次华山论剑时，一灯用的是什么功夫？",
  "kind": "failure",
  "checks": ["citation", "attribution"],
  "holdout": false,
  "created_at": "2026-12-09T01:53:17+08:00"
}
```

`kind`：

- `real`：真实问题；
- `failure`：已知失败；
- `genre_trap`：跨类型陷阱；
- `holdout`：不参与选择，只做最终验证。

### 6. 评测结果

```json
{
  "id": "eval_01H...",
  "book_id": "射雕英雄传-...",
  "prior_id": "prior_01H...",
  "probe_id": "probe_01H...",
  "passed": true,
  "score": 0.9,
  "tool_calls": 3,
  "elapsed_ms": 42000,
  "usage": {"prompt_tokens": 12000, "cached_tokens": 8000},
  "notes": "归因正确，引用落在第 34 章"
}
```

### 7. 状态机

#### Wiki

```text
candidate → active → disputed → archived
     │          │          │
     └──────────┴──────────┴──→ archived
```

- `candidate`：候选，未进检索主集；
- `active`：已核对，可检索；
- `disputed`：与现有条目冲突，需人工/再次核对；
- `archived`：移出主集，保留历史。

#### 阅读先验

```text
candidate → active → superseded
     │          │
     └──────────┴──→ archived
```

- 每个 session 固定 `prior_id`；
- 新版本只在新会话或压缩后生效。

#### Journal / Eval

Append-only，不修改历史。

### 8. 接口草案

```python
class JournalStore:
    def append(self, entry: JournalEntry) -> None: ...
    def since(self, cursor: int) -> list[JournalEntry]: ...
    def cursor(self) -> int: ...


class WikiStore:
    def upsert_candidate(self, entry: WikiEntry) -> None: ...
    def get(self, entry_id: str) -> WikiEntry | None: ...
    def promote(self, entry_id: str) -> None: ...
    def quarantine(self, entry_id: str, reason: str) -> None: ...
    def archive(self, entry_id: str) -> None: ...
    def search(
        self,
        query: str,
        *,
        status: str = "active",
        limit: int = 20,
    ) -> list[WikiEntry]: ...
    def digest(self, entry_ids: list[str]) -> str: ...


class PriorStore:
    def save_candidate(self, prior: PriorVersion) -> None: ...
    def active(self, book_id: str) -> PriorVersion | None: ...
    def promote(self, prior_id: str) -> None: ...
    def archive(self, prior_id: str) -> None: ...


class ProbeStore:
    def cases(
        self,
        book_id: str,
        *,
        include_holdout: bool = False,
    ) -> list[ProbeCase]: ...


class SelectionRunner:
    def run(
        self,
        book_id: str,
        candidates: list[PriorVersion],
    ) -> SelectionResult: ...
```

### 9. 选择算法

```text
baseline = evaluate(no_prior, probes)
candidates = librarian.propose(book, journal, wiki, previous_prior, n=3)
results = [evaluate(candidate, probes) for candidate in candidates]

best = max(results, key=fitness)
if best.pass_rate > baseline.pass_rate + epsilon:
    if best.length <= MAX_LENGTH:
        prior_store.promote(best.id)
        prior_store.archive_others()
    else:
        keep_as_candidate(best)
else:
    keep_no_prior()
```

`fitness` 是字典序：

```text
1. hard_pass（引用/归因硬门槛）
2. probe_pass_rate
3. -tool_calls
4. -latency_ms
5. -length
```

### 10. 触发

不做实时进化。触发条件：

- 手动“整理这本书”；
- 新增 Journal 达到 N 条（建议 30）；
- 连续出现 2 次同类失败；
- 空闲批量；
- 每周兜底一次。

抽取和选择都在离线/后台跑，不进回答热路径。

### 11. 成本与缓存

- 阅读先验变更会破坏系统提示前缀缓存；
- 因此按 session 固定，只在新会话/压缩后切换；
- Wiki 通过工具检索，不影响前缀缓存；
- 选择评测不在用户请求里跑；
- 每次候选数量小（3 个），避免评测成本爆炸。

### 12. 失败护栏

- 没有来源 → 只能进 candidate；
- 与现有条目冲突 → disputed，不覆盖；
- 置信度低 → 不进 digest/先验；
- 用户纠正 → 先核对，不自动进 active；
- 超长 → 拒绝写入；
- 连续无贡献 → 归档；
- holdout 失败 → 不晋升；
- 坏先验 → 回到无先验。

---

## 八、分阶段计划

阶段 24 的细计划见：

`docs/PLAN_24_JOURNAL_HANDOFF_20261209-020403.md`

| 阶段 | 内容 | 产物 | 验收 |
| --- | --- | --- | --- |
| 23 | 本文档：数据模型、状态机、接口、选择算法 | 设计文档 | 逻辑闭环，可据此写代码（已完成） |
| 24 | Journal + 压缩交接：每轮记账、摘要锚点、压缩后 digest | Journal 存储 + Agent 接线 + 测试 | 压缩后仍能通过锚点恢复事实；无 LLM |
| 25 | 知识层 substrate：Wiki/Prior/Probe 的 JSONL 存储 | `knowledge.py` + 测试 | 增删查、状态流转、版本回滚；无 LLM |
| 26 | Librarian：手动触发抽取 | 候选 Wiki/先验入库，带来源和状态 | 不自动进 active；冲突可见 |
| 27 | 阅读先验进化选择（含 pilot） | 3 候选、探针、适应度、晋升/归档 | 每本书可选/拒绝先验；长度硬上限 |
| 28 | 评测飞轮 | 失败样本入库、回归集、发布门禁 | 改 prompt/tool/Wiki 前后回归 |
| 29 | SQLite | 知识层索引与查询 | 文件仍为原文；可重建；迁移测试 |
| 30 | 多用户/共享知识/业务反哺 | 权限、隔离、审计 | 未来阶段，暂不启动 |

---

## 九、暂缓与未来

### 暂缓

- 业务反哺内容；
- 多用户共享 Wiki；
- 跨书知识迁移；
- 自动定时抽取；
- 前端知识面板；
- 自动改写全局 prompt；
- SQLite 迁移。

### 未来

- 共享 Wiki 的审核/权限；
- 用户私有候选队列；
- 跨书“阅读模式”迁移；
- 评测集的红皇后更新；
- 业务指标和知识增长的关系。

---

## 十、一句话

> **Wiki 让书越问越厚，阅读先验让这本书越读越准，Journal 让两者在压缩后仍然可再生，进化选择让它们不靠拍脑袋。**
