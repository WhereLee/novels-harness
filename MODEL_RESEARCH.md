# 模型与协议调研（2026-12-05）

> 目标：先跑通 MiMo Flash 的两问连续对话，再做 MiMo Pro / MiMo Flash / DeepSeek Flash
> 三模型对比。本文只记录事实、差异和待确认项，不写代码。

## 1. 模型与端点

| 提供商 | 模型 ID | Base URL | 协议 |
| --- | --- | --- | --- |
| MiMo | `mimo-v2.6-flash`、`mimo-v2.6-pro` | 现有 `.env`：`https://token-plan-cn.xiaomimimo.com/v1`；官方示例：`https://api.xiaomimimo.com/v1` | Chat Completions、Responses |
| DeepSeek | `deepseek-flash`（DeepSeek-V4.1-Flash-1017） | `https://api.deepseek.com` | Chat Completions、Responses、Anthropic Messages |

补充：

- MiMo 两个模型都是 1M 上下文、128K 最大输出，支持函数调用、结构化输出、联网搜索。
- DeepSeek `deepseek-flash` 上下文 1,048,576，最大输出 393,216。
- 现有 MiMo key 是配 `token-plan-cn.xiaomimimo.com` 的；官方文档示例用
  `api.xiaomimimo.com`。先用现有配置，出现 401/404 再切换，不要直接改掉能用的地址。

## 2. 联网搜索

### MiMo

- 通过 Chat Completions 的 `web_search` 工具调用。
- 需要先在 MiMo Console 的 Plugin Management 里开通 Web Search Plugin。
- 支持 `force_search`、`max_keyword`；搜索插件按调用次数单独计费。
- 官方 Web Search 文档写明：**目前只支持 OpenAI Chat Completions，其他协议暂不支持**。
  所以“先在线搜索、再读原文”的 MiMo 流程应走 Chat Completions。

### DeepSeek

- `deepseek_web_search` / `deepseek_read_url` 工具在 Messages、Responses、
  Chat Completions 三种协议都可用，搜索和读链接由服务端完成。
- Responses 里的内置 `web_search` 工具目前只支持 `deepseek-v4-pro`；
  `deepseek-flash` 要用 DeepSeek 扩展的 `deepseek_web_search`。
- 另有独立 Search API，可作为后续统一搜索层。

结论：两家都能联网，但调用方式不同。MiMo 的联网能力目前以 Chat Completions 为准；
DeepSeek 的 `deepseek-flash` 用 `deepseek_web_search`。为了多模型可比，第一版应统一走
**Chat Completions**。

## 3. Chat Completions vs Responses

| 维度 | Chat Completions | Responses |
| --- | --- | --- |
| 端点 | `POST /chat/completions` | `POST /responses` |
| 输入 | `messages` 数组 | 字符串或 typed input items |
| 输出 | `choices[0].message` | `output` 数组 / `output_text` |
| 状态 | 无状态，客户端回传历史 | OpenAI 默认存储；DeepSeek 无状态；MiMo 需实测 |
| 工具 | function calling；MiMo 的 web_search 插件 | function calling；部分模型有服务端 web_search |
| 流式 | SSE，`data: [DONE]` 结束 | 语义化 SSE 事件，`response.completed` 结束 |
| 兼容性 | 高，MiMo/DeepSeek 都支持 | 中，按厂商/模型支持程度不同 |
| 适合 | 多模型应用、简单 agent loop | OpenAI/Codex 风格、内置工具、typed items |

对 DeepSeek 特别注意：它的 Responses API 是**无状态**的，
`previous_response_id`、`conversation`、`store` 都不支持；多轮仍要客户端回传历史。
所以它并不是“用了 Responses 就自动有记忆”。

### 对项目的建议

第一版以 **Chat Completions** 为主：

1. MiMo 的联网搜索文档只保证 Chat Completions。
2. 两家都支持，模型切换成本最低。
3. 流式、token 计量、工具调用都更容易统一。
4. Responses 可以作为后续适配层，用于 Codex 兼容或 DeepSeek-v4-pro 的服务端搜索，
   但不作为第一版主协议。

## 4. 实验协议（待确认后执行）

### 模型顺序

1. `mimo-v2.6-flash`：先跑通两问连续对话。
2. 跑通后，对比：
   - `mimo-v2.6-pro`
   - `mimo-v2.6-flash`
   - `deepseek-flash`

### 固定问题（同一会话，按顺序）

1. 你认为《射雕英雄传》中设定比较好的武功/武学是什么？
2. 推荐一个《射雕英雄传》中的角色。

### 每个模型的流程

1. 先联网搜索，保存搜索来源。
2. 再读本地原文：`v1/novels/射雕英雄传/raw/`。
3. 给出证据式回答：主张 + 原文引用 + 章节/行号 + 判断级别
   （原著明说 / 可推断 / 主观）。
4. 第二问必须能看到第一问的回答和来源，用来测试上下文连贯与锚定。
5. 记录：完整回答、引用、搜索用量、token、延迟。

### 公平性要求

三个模型必须看到**同一批原文片段**，不能各自检索不同证据；否则比的是检索运气，
不是模型能力。可以先由人固定一组章节/段落，再让三个模型基于同一材料回答。

## 5. 待确认

- MiMo Console 的 Web Search Plugin 是否已开通。
- 现有 MiMo key 对 `token-plan-cn` 是否仍有效；是否需要切到 `api.xiaomimimo.com`。
- DeepSeek key 填入 `v2/.env`（和 MiMo 共用同一个 env 文件）。
- 是否同意“同一批原文片段”作为公平对比的输入。
- 先用 Chat Completions 作为主协议。

## 6. 本轮不做

- 不写实验 runner，不写项目代码。
- 不调用付费模型；等 key、插件和协议确认后再跑。
