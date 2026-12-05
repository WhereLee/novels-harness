# Stage 11 报告：按需 verifier

## 目标

Stage 10 的结论是：引文护栏能抓“编原话”，但抓不到“把华筝的事挂到成吉思汗头上”。
这一阶段评估现有 `AnswerVerifier` 能不能补这一层，以及代价是否适合默认开启。

## 改动

原来的 verifier prompt 要求：

- `contradicted`：改成正确说法；
- `unverified`：改成“我记得/待核”或删掉。

结果是把整篇回答改得发软，`待核` 满天飞，书友感下降。

现在改成：

- `contradicted`：只改这一句；
- `unverified`：只在 `issues` 里标出，不改 `corrected_answer`；
- 不给整篇回答加“待核”，不把 supported 的句子改得更保守。

这样 verifier 只做“纠错”，不做“整篇降调”。

## 结果：四类挑战

| 挑战 | 耗时 | prompt | completion | llm | 工具 | issues |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| ai-right | 28.4s | 37,782 | 1,426 | 9 | 2 | 9（6 supported / 3 unverified） |
| ambiguous | 51.8s | 137,783 | 1,974 | 17 | 10 | 4 unverified |
| partial | 54.2s | 172,161 | 2,366 | 14 | 10 | 1 contradicted / 3 unverified |
| user-right | 30.1s | 47,163 | 1,478 | 11 | 4 | 7（4 supported / 3 unverified） |
| 合计 | **164.4s** | **394,889** | **7,244** | **51** | **26** | **24** |

对比 Stage 10 的不开 verifier 均值：

| 指标 | 不开 verify | 开 verify | 变化 |
| --- | ---: | ---: | --- |
| 总耗时 | 67.2s | 164.4s | +144.6% |
| prompt | 134,913 | 394,889 | +192.7% |
| completion | 2,105 | 7,244 | +244.1% |
| 工具 | 19.5 | 26 | +33.3% |

## 质量

- 最终回答里 `待核` 出现 **0 次**；verifier 不再把整篇改软。
- `ai-right` 修正了“成吉思汗遗书/密信”的归属，改成华筝传信。
- `user-right` 确认了铁枪庙的分工和南希仁的“十”字线索，回答保持肯定。
- `ambiguous` 的 4 条 unverified 只进 issues，没有改正文；正文仍然明确。
- `partial` 修正了 1 条 contradicted，但没有把其余 unverified 全塞进回答。

仍然存在的问题：

1. verifier 的工具预算只有 5 次，复杂题会漏核；`ambiguous` / `partial` 都有
   “工具次数不够，未能核实”的 issue。
2. `unverified` 不改正文，意味着“没核到但也没被推翻”的断言仍会留在回答里。
   这是有意的取舍：避免把回答改软，但高风险场景需要人看 issues。
3. verifier 成本很高：约 2.4 倍时间、2.9 倍 prompt。

## 决策

- **默认关闭 `--verify`。** 普通聊天用 source/quote 护栏即可。
- **高风险题手动开：** 命案、结局、版本差异、具体章号/谁做了什么。
- **不把 verifier 接进每轮对话。** 它会破坏聊天节奏，且成本高。
- **verifier 的输出分两层：** `corrected_answer` 只修 contradicted；`issues` 保留
  supported/unverified，供人判断。

## 下一阶段

Stage 12：轻量 claim-level 归属检查。

- 不跑完整 verifier，只检查“第X章 + 人物/事件”的归属；
- 例如“第40章 华筝传信” vs “成吉思汗遗书”；
- 目标是抓 Stage 10 那种非引文类滑落，成本控制在 +5s 内；
- 如果做不到，就保持现状，把高风险题交给 `--verify`。

## 验收

- verifier 不再输出满篇“待核”。
- contradicted 能被修正；unverified 只进 issues。
- 成本数据完整；默认关闭的决定有依据。
- 测试通过；没有新增 CI、没有提交 `.env` / `runs/` / 语料。
