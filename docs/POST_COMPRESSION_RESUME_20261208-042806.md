# 手动压缩后的恢复提示词

- 时间：2026-12-08 04:28:06 +08:00
- 分支：`feat/book-map-redesign`
- 用途：上下文手动压缩后，用最短提示恢复工作状态

---

## 压缩后直接发给我的提示词

```text
继续 harness 第一阶段。先读这两份文档：

docs/ALIGNMENT_20261208-042008.md
docs/HARNESS_MATURITY_20261208-041216.md

然后从 token 估算器 + 预算配置开始。
不要重新引入全书小抄。
当前分支：feat/book-map-redesign。
```

---

## 恢复后必须记住的状态

- 当前是单机单用户，本地文件存储；
- 已砍掉逐章概写、book_brief、上传后自动阅读档案；
- 当前上传只切章、建原文索引，直接 ready；
- Agent 靠目录、search_text、read_chapter、引用工作；
- Responses 默认，Chat Completions 应急回退；
- 第一阶段只做：
  1. token 预算；
  2. 手动压缩；
- 暂不引入 Redis；
- SQLite 放到第二阶段；
- 不恢复全书小抄；
- 650K 是 token 输入预算，不是字符；
- 输出预留是 65,536 token；
- 压缩不删除原始 session。

---

## 第一阶段配置

```text
BOOKFRIEND_CONTEXT_TOKENS=650000
BOOKFRIEND_OUTPUT_RESERVE_TOKENS=65536
BOOKFRIEND_COMPACT_AT_TOKENS=520000
BOOKFRIEND_KEEP_RECENT_TOKENS=120000
BOOKFRIEND_TOOL_RESULT_TOKENS=120000
BOOKFRIEND_COMPACTION_SUMMARY_TOKENS=12000
```

---

## 第一阶段第一步

实现：

1. token 估算器；
2. 预算配置；
3. usage 校准；
4. 不先改前端。

做完估算器和配置后，再改自动压缩。
