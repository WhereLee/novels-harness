# Shadow diff（V1-10b）

- 时间：2026-12-11T20:13:04.529868+00:00
- 问题 sha256：`508e38241eb510e7`
- provider/model：old `mimo/mimo-v2.6-flash`，new `mimo/mimo-v2.6-flash`

| 维度 | 旧 BookFriendAgent | 新 harness | 判定 |
|---|---|---|---|
| status | ok | ok | 一致 |
| answer | 352 chars / `a7fd73b1af8d03fe` | 272 chars / `8ff1b9780f1619b3` | D-52 质量差异记录 |
| citations | 12 | 12 | 存在性一致；数量差异按 D-52 记录 |
| usage | `{"prompt_tokens": 4641, "completion_tokens": 434, "reasoning_tokens": 0, "cached_tokens": 12096, "cache_miss_tokens": 0, "llm_calls": 3, "tool_calls": 3, "web_calls": 0}` | `{"inputTokens": 10973, "outputTokens": 1306, "totalTokens": 61687, "cacheReadTokens": 49408, "reasoningTokens": 0}` | 双方均有记录 |
| tools | search_text, search_text, read_chapter | search_text, search_text, search_text, list_chapters, search_text, search_text, search_text, search_text, read_chapter | 交集 read_chapter, search_text |

## 解释

- 旧 loop 的答案质量重写（去谄媚开头、forced-quote 重写、仅计划重试、段落去重）按 D-52 不在 V1-10b 复刻，owner=V1-11；引用/状态/工具必须一致。
- 答案正文只记录长度与 sha256，不记录完整问题或密钥。
- usage 双方均已记录（old=prompt/completion/cached/llm_calls/tool_calls；new=input/output/cacheRead/totalTokens 的每步累加）。两者计数口径与工具轮数不同，按 D-52 不判等；缺任何一侧即 open。

## 证据

**Evidence** `scripts/v1_10b_shadow.py:68-76`

```python
def run_new(library: Library, record) -> dict:
    harness = ProductionHarness(library)
    harness.bootstrap()
    created = harness.create_session(record.id, "shadow")
    session_id = created["id"]
    runtime = harness.open_runtime(session_id)
```

## Open items

- 无
