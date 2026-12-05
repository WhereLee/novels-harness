# Stage 12 报告：轻量 claim-level 归属检查

## 目标

Stage 10 发现：引文护栏能抓“编原话”，但抓不到“把华筝的事挂到成吉思汗头上”。
这一阶段做一个比完整 verifier 便宜得多的 claim-level 检查：

- 只查“第X章 + 谁做了什么”；
- 目标额外延迟 +5s 以内；
- 默认关闭，高风险题手动开。

## 实现

新增 `bookfriend/claims.py`：

1. **抽 claim**
   - 按句切分，保留最近一次出现的 `第X章` 上下文；
   - 只取 2 条最像“归属断言”的句子；
   - 跳过以“你”开头的用户复述和问句。

2. **本地取证**
   - 从 claim 里取：引文、关键词、4～6 字 n-gram、人物名；
   - 在指定章内 `search_chapter`，取命中行前后各 1 行；
   - 不调用工具循环，纯本地检索。

3. **一次判断**
   - 把 claim + 最多 6 段本地原文片段交给模型；
   - `thinking=disabled`，`max_tokens=512`，只输出：
     `supported / contradicted / unverified` + 最小修正 + evidence；
   - `contradicted` 才在回答末尾追加“（校正：……）”，
     `supported/unverified` 只进 trace，不改正文。

4. **入口**
   - `python -m bookfriend chat --claim-check`
   - `python -m bookfriend challenges --claim-check`
   - `python -m bookfriend challenge --id ai-right --claim-check`
   - 默认关闭。

## 受控测试（3 条 claim）

| Claim | 结果 | 耗时 | prompt | completion |
| --- | --- | ---: | ---: | ---: |
| 第40章，黄蓉从成吉思汗遗书拆出“我师南攻，将袭襄阳” | contradicted | 2.4s | 1,148 | 118 |
| 第40章，郭靖守襄阳、假传圣旨夺兵权 | supported | 1.6s | 1,087 | 76 |
| 第14章，黄药师创旋风扫叶腿，想让四名弟子重新走路 | supported | 1.8s | 615 | 66 |

- 总计约 **5.8s / 3 条 claim**，平均约 2s/条，0 工具。
- 第一条被纠正为“郭靖从雄雕足上皮革筒得到情报，不是黄蓉从成吉思汗遗书拆出”。
  它没有补出“华筝”，但把错误归属抓住了。
- 后两条正确判 supported，没有误伤。

## 集成测试（四类挑战）

同一组挑战，开 `--claim-check`：

| 指标 | 不开 | 开 claim-check | 变化 |
| --- | ---: | ---: | --- |
| 总耗时 | 67.2s | 84.2s | +25.3% |
| prompt | 134,913 | 173,353 | +28.5% |
| completion | 2,105 | 2,437 | +15.8% |
| 工具 | 19.5 | 19 | -2.6% |
| 检查 claim 数 | 0 | 8 | — |
| contradicted | 0 | 0 | — |
| 追加校正 | 0 | 0 | — |

- 平均每题多约 4.3s，接近 +5s 目标。
- 这一轮没有出现需要纠错的 claim；受控测试证明它能纠错。
- 8 条 claim 里多数是 `unverified`，因为片段没覆盖整句的所有断言；
  `unverified` 不改正文，所以没有把回答改软。

## 质量与限制

好的地方：

- 不跑工具循环，成本远低于完整 verifier（164.4s）；
- 只改 contradicted，不把整篇加“待核”；
- 能抓“第X章 + 错误归属”这种非引文滑落；
- 支持/不支持的判断有本地片段作依据。

限制：

1. claim 抽取是启发式；一句话里混多个断言时，可能只核到一部分。
2. 本地检索片段最多 6 段；证据没覆盖到就只能是 `unverified`。
3. 只检查 2 条 claim/回答；复杂回答可能还有别的断言。
4. 目前只处理“章节 + 归属”，不处理纯价值判断和跨书比较。
5. 默认关闭；它不是“全知事实校验器”。

## 决策

- **普通聊天默认不开 claim-check。** source/quote 护栏已经够用。
- **高风险题建议开 `--claim-check`：** 命案、结局、版本差异、具体章号/谁做了什么。
- **完整 `--verify` 仍只用于最高风险场景。** claim-check 是便宜的第一层，
  verifier 是贵的第二层。
- **不把 claim-check 接进固定 dialogue benchmark 的默认路径**，避免影响聊天节奏。

## 下一阶段

Stage 13 可选：

1. 把 claim 抽成更小的原子断言（章节 + 人物 + 动作），减少 `unverified`；
2. 对 `unverified` 做一次“补检索”，仍不够就保持不改；
3. 统计 claim-check 在真实多轮里的纠正率，再决定是否对高风险题默认开启。

或者停在 harness 阶段，不再加产品化复杂度。

## 验收

- 受控测试能抓错误归属，正确 claim 不误伤。
- 集成测试额外成本约 4.3s/题，低于完整 verifier。
- 默认关闭；不改变普通 chat 的回答风格。
- 测试 48 passed；没有新增 CI、没有提交 `.env` / `runs/` / 语料。
