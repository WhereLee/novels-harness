# 阶段 27：阅读先验选择

- 时间：2026-12-09 03:06:00 +08:00
- 分支：`feat/book-map-redesign`
- 前置：`v0.26-librarian`
- 状态：已实现
- 范围：候选先验评估、探针、baseline、成本约束、holdout、session 固定先验
- 不做：自动定时进化、自动生成候选、前端、全局 prompt 改写

---

## 一、目的

阶段 26 能生成候选先验，但候选不等于可用。

阶段 27 解决：

> 这段几百字的先验，究竟有没有降低错误率、有没有拖慢回答？

只有真实探针上明显优于 baseline 的候选才晋升；不如 baseline 就拒绝。  
允许“没有先验”。

---

## 二、CLI

```bash
PYTHONPATH=src python -m bookfriend.prior_selection \
  --book 射雕英雄传-20261207190821 \
  --max-candidates 3
```

可选导入探针：

```bash
PYTHONPATH=src python -m bookfriend.prior_selection \
  --book 射雕英雄传-20261207190821 \
  --probes-file probes.json \
  --max-candidates 3
```

dry-run：

```bash
PYTHONPATH=src python -m bookfriend.prior_selection \
  --book 射雕英雄传-20261207190821 \
  --dry-run
```

---

## 三、探针

探针存储使用阶段 25 的 `probes.jsonl`：

```json
{
  "id": "probe-1",
  "book_id": "射雕英雄传-...",
  "question": "第一次华山论剑时，一灯用的是什么功夫？",
  "kind": "real",
  "checks": ["citation", "attribution"],
  "expect": {
    "must_include": ["一阳指"],
    "must_exclude": ["王重阳用一阳指"],
    "min_citations": 1
  },
  "holdout": false,
  "status": "active"
}
```

判定：

- `must_include`：回答必须包含所有字符串；
- `must_exclude`：回答不能包含任何字符串；
- `min_citations`：至少有多少个 read/search 引用；
- `holdout=true`：不参与选择，只做最终回归。

没有配置 `expect` 的探针不会参与选择。

---

## 四、条件与指标

每个条件用同一本书、同一模型、同一工具集：

```text
baseline：无先验
active：当前 active 先验（如果存在）
candidate：候选先验 1..3
```

每个条件跑同一组 selection probes。

指标：

- 通过数 / 通过率；
- 平均工具调用；
- 平均耗时；
- 平均 prompt token；
- 先验长度。

---

## 五、晋升规则

按字典序：

```text
1. 通过数
2. 工具调用更少
3. 耗时更短
4. 先验更短
```

硬约束：

- 候选通过数必须严格高于 reference（active，否则 baseline）；
- 平均工具调用不超过 reference 的 1.2 倍 + 2 次；
- 平均耗时不超过 reference 的 1.15 倍 + 10 秒；
- 先验不超过 800 字；
- 有 holdout 时，候选 holdout 通过数不能低于 reference。

只有全部满足才 `promote`。  
否则 `rejected`，不改变 active。

如果没有任何候选，状态是 `no_candidates`；  
如果没有任何可判定探针，状态是 `no_probes`。

---

## 六、session 固定先验

先验变更会破坏系统提示前缀缓存，所以：

- 新会话创建时，固定当前 active prior id；
- 已有会话继续使用创建时固定的版本；
- active 变更只影响新会话；
- 被 superseded 的旧版本仍可被固定会话读取；
- archived 版本不再注入。

`SessionMeta` 新增：

```text
prior_id
```

`BookFriendAgent` 新增：

```text
reading_prior
reading_prior_id
```

注入格式：

```text
[阅读先验，仅用于选择注意点；与原文冲突时以原文为准]
...
```

---

## 七、报告

写入：

```text
knowledge/prior_selection.json
```

包含：

- status / approved / winner_id / reason；
- baseline、active、candidate 各条件；
- 每个 probe 的 run；
- holdout 结果；
- usage 汇总；
- 时间。

---

## 八、真实 pilot

在临时复制的《射雕》书库上：

```text
selection probes = 2
candidate = 1
conditions = baseline + candidate
agent runs = 4
```

结果：

```text
baseline:  2/2 passed, 3.0 tool calls, 22.2s avg
candidate: 2/2 passed, 3.5 tool calls, 66.1s avg
```

结论：

```text
rejected
reason = 没有提高通过数
```

候选先验没有提高正确率，反而更慢，所以没有晋升。  
这正是阶段 27 应该做的事：**不是证明先验有用，而是允许先验被拒绝。**

临时书库和探针文件已删除。

---

## 九、测试

新增 `tests/test_prior_selection.py`：

- 候选优于 baseline 时晋升；
- 没有候选提升时拒绝；
- holdout 回退时拒绝；
- dry-run 不调用 agent；
- 无探针时 no_probes；
- 工具调用/成本约束；
- 先验候选/active 条件。

新增 server 测试：

- 新会话固定 active prior；
- 旧会话保持无先验；
- agent 收到 `reading_prior` / `reading_prior_id`。

全量测试：

```text
144 passed
```

---

## 十、已知限制

1. 探针判定是确定性子串/引用检查，不是语义 judge。
2. 真实 pilot 只有 2 题、1 个候选，不是统计结论。
3. 候选先验仍来自阶段 26 的 LLM 抽取，选择器不生成候选。
4. 没有自动定时进化；每次手动运行。
5. 没有并发运行锁。
6. 没有前端/HTTP API。
7. 先验注入会增加系统 prompt 长度；session 固定策略避免中途缓存失效。

---

## 十一、下一步

阶段 28：评测飞轮。

目标：

- 失败样本入库；
- 回归集；
- 改 prompt/tool/Wiki 前后跑回归；
- 发布门禁；
- holdout 和失败类型统计。
