# tests/fixtures/nonfiction_smoke.json
- sha256: f626aabe60e0d1daaaa27090d2a107293d7f130d2e583647127b9259d5656abd
- category: test
- loc: 17
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供非虚构题材的微型语料，作为冒烟测试的书籍内容输入。
- 以 title + paragraphs 结构承载可检索、可按 id 回读的段落集合。
- 让工具调用（按术语检索、按 id 读段）有稳定的离线数据源。

## 关键实现
- L2 title 为 "Notes on the Analytical Engine"（分析机笔记），标识整份语料的书题。
- L3-L16 paragraphs 为三个对象：p1 讲 Babbage 设计分析机用于任意数学运算；p2 讲 Ada Lovelace 描述分析机可处理符号并写下首个公开算法；p3 讲分析机未完工但其设计预示存储程序与条件分支。
- 每段同时提供 id（p1/p2/p3）与 text 两个字段，id 用作工具回调的键，text 用作子串检索与回填内容。

## 依赖与契约
- 消费方：tests/test_harness_v1_04_nonfiction_smoke.py 的 `_corpus()` 以 `Path(__file__).parent / "fixtures" / "nonfiction_smoke.json"` 读取，并用 corpus["paragraphs"] 注册 lookup（按 term 小写子串匹配）与 read_note（按 id 命中）两个工具。
- 也被 tests/test_harness_v1_11b_probe.py 的非虚构探针用例引用（同名用例语义）。
- 契约：顶层键 title 与 paragraphs，段落对象必须含 id 与 text。

## 风险与边界
- 只有三段英文段落，检索工具的行为断言以小样本为准，未覆盖空结果或多段同词命中。
- 段落 id 采用 p1-p3 简单命名，消费方若假设更复杂 id 格式需自行扩展。
- 文件为静态数据，内容更新会影响依赖其文本的断言（未发现其它文件对该文本硬编码断言）。
