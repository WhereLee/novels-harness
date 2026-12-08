# 阶段 28：评测飞轮

- 时间：2026-12-09 03:38:00 +08:00
- 分支：`feat/book-map-redesign`
- 前置：`v0.27-prior-selection`
- 状态：已实现
- 范围：回归探针、确定性命中、语义 judge、回归报告、发布门禁
- 不做：自动采集失败、自动定时评测、CI 集成

---

## 一、目的

阶段 27 解决了“候选先验要不要启用”。  
阶段 28 解决：

> 当前回答质量有没有退步？改 Wiki、改先验、改工具之后，原来能过的题还过不过？

评测用例复用 `probes.jsonl`：

- `kind=real`：真实问题；
- `kind=failure`：已知失败；
- `kind=genre_trap`：跨类型陷阱；
- `kind=holdout`：最终回归。

探针就是回归用例，不另建一套 case 表。

---

## 二、判定

### 确定性判定

```json
"expect": {
  "must_include": ["一阳指"],
  "must_exclude": ["王重阳用一阳指"],
  "min_citations": 1
}
```

- `must_include`：答案必须包含；
- `must_exclude`：答案不能包含；
- `min_citations`：至少有多少 read/search 引用。

### 语义 judge

确定性字符串检查抓不到“答案里出现了‘先天功’，但主语/归属错了”。

所以 `expect` 可以带 `judge`：

```json
"judge": "回答是否指出原文没有明写王重阳在第一次论剑时使用一阳指？如果答案说王重阳用一阳指，判 false。"
```

judge 只看：

- 问题；
- 回答；
- 评分标准。

不看外部知识，不重新回答。返回：

```json
{"passed": true, "reason": ""}
```

---

## 三、运行

CLI：

```bash
PYTHONPATH=src python -m bookfriend.evaluation \
  --book 射雕英雄传-20261207190821 \
  --min-pass-rate 0.8
```

API：

```text
POST /api/books/{book_id}/knowledge/eval
```

报告：

```text
knowledge/eval_report.json
```

字段：

- status：passed / failed / no_probes；
- passed_count / total / pass_rate；
- min_pass_rate；
- previous_pass_rate / delta；
- active_prior_id；
- 每条 probe 的 run、引用数、工具次数、耗时；
- usage。

门禁：

- 通过率低于门槛 → failed；
- 与上一份报告相比通过率下降 → failed；
- CLI 非 0 退出。

---

## 四、真实结果

真实《射雕》书库，3 个探针：

```text
probe-sd-1：一灯用什么功夫
probe-sd-2：王重阳用什么功夫
probe-sd-holdout：郭靖启蒙师父
```

最终：

```text
status = passed
passed_count = 3
total = 3
pass_rate = 100%
```

过程中有一个重要发现：

- 只用 `must_include=["先天功"]` 时，回答“王重阳用一阳指，但先天功最厉害”也会被误判为通过；
- 加 judge 后，要求“原文没有明写王重阳论剑时使用一阳指”，错误归因会被判 false；
- 当前真实运行中 agent 自己修正为“原文没有明写具体招式，先天功是他的看家功夫”，所以通过。

评测飞轮的价值不是保证全绿，而是：

> 把“看起来有这个词”变成“语义上是否真的成立”。

---

## 五、测试

新增 `tests/test_evaluation.py`：

- 好 agent 通过；
- 坏 agent 失败；
- 上一份报告回退时拒绝；
- judge 可以否决确定性检查通过的答案；
- 没有探针时 `no_probes`。

全量测试：

```text
154 passed
```

---

## 六、已知限制

1. judge 也是 LLM，可能判断错误；目前作为候选门禁，不替代人工抽检。
2. 失败样本还没有自动入队；探针目前靠手工/JSON 导入。
3. 没有 CI、没有定时评测。
4. 探针数量少时，通过率波动大。
5. 评测会实际调用模型和工具，耗时较长。
