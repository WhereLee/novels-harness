# Shadow diff（V1-10b）

- 时间：2026-12-11T22:14:02.644687+00:00
- 问题 sha256：`508e38241eb510e7`
- provider/model：old `mimo/mimo-v2.6-flash`，new `mimo/mimo-v2.6-flash`

| 维度 | 旧 BookFriendAgent | 新 harness | 判定 |
|---|---|---|---|
| status | ok | ok | 一致 |
| answer | 261 chars / `a7dfe3435239526a` | 193 chars / `1bfd3715a8821f7e` | D-52 质量差异记录 |
| citations | 11 | 12 | 存在性一致；数量差异按 D-52 记录 |
| usage | `{"prompt_tokens": 5740, "completion_tokens": 809, "reasoning_tokens": 0, "cached_tokens": 22528, "cache_miss_tokens": 0, "llm_calls": 4, "tool_calls": 3, "web_calls": 0}` | `{"inputTokens": 6735, "outputTokens": 339, "totalTokens": 23202, "cacheReadTokens": 16128, "reasoningTokens": 0}` | 双方均有记录 |
| tools | search_text, search_text, read_chapter | search_text, search_text, read_chapter | 交集 read_chapter, search_text |

## 解释

- 旧 loop 的答案质量重写（去谄媚开头、forced-quote 重写、仅计划重试、段落去重）按 D-52 不在 V1-10b 复刻，owner=V1-11；引用/状态/工具必须一致。
- 答案正文只记录长度与 sha256，不记录完整问题或密钥。
- usage 双方均已记录（old=prompt/completion/cached/llm_calls/tool_calls；new=input/output/cacheRead/totalTokens 的每步累加）。两者计数口径与工具轮数不同，按 D-52 不判等；缺任何一侧即 open。

## 证据

一次性脚本 `scripts/v1_10b_shadow.py` 随 V1-11b 删除（依赖已删的 `agent.py`）；以下为落盘产物。

**Evidence** `docs/harness-v1/V1-10b-shadow.json:1-12`

```json
{
  "generatedAt": "2026-12-11T22:14:02.644687+00:00",
  "provenance": {
    "commit": "2cb1d8defaf4cfb6c2d97413ffee07d4bf21dbf7",
    "codeCommit": "dc63ba30a89c28e6d5105edd6c62cda9a11637b3",
    "dirty": false,
    "dirtyCode": false,
    "codePaths": [
      "src",
```

## Open items

- 无
