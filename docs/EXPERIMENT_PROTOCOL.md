# 实验协议 v0.1

## 1. 模型

| 别名 | Provider | Model ID |
| --- | --- | --- |
| mimo-pro | MiMo | `mimo-v2.6-pro` |
| mimo-flash | MiMo | `mimo-v2.6-flash` |
| deepseek-flash | DeepSeek | `deepseek-flash` |

每个模型跑 2 轮，共 6 组。

## 2. 问题

同一会话，按顺序：

1. 你认为《射雕英雄传》中设定比较好的武功/武学是什么？
2. 推荐一个《射雕英雄传》中的角色。

Q2 必须能看到 Q1 的回答、citations、web sources 和工具摘要。

## 3. 单组流程

1. **WEB**：模型联网搜索，输出研究简报 + sources。
2. **LOCAL**：模型用本地工具查原文，直到 `finish`。
3. **RECORD**：保存 answer/citations/trace/usage。

## 4. 输出顺序

按以下顺序贴：

1. mimo-flash run1
2. mimo-flash run2
3. mimo-pro run1
4. mimo-pro run2
5. deepseek-flash run1
6. deepseek-flash run2

每组包含 Q1/Q2 两条回答。

## 5. 评估

每个模型两轮中选更好的一轮，但两轮都保留。比较：

- 检索质量
- 引用/实体绑定
- 上下文连贯
- 主观判断质量
- 成本/延迟

## 6. 失败处理

- web search 不可用：记录并标记 degraded，不伪造来源。
- 模型不调用工具：记录 tool discipline 问题。
- 输出截断：记录 finish_reason，不静默重试。
- 超过硬上限：记录并停止该组。
