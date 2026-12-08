# ROADMAP

## 总目标

做一个可回退、可评测的书友 agent harness：

- 像书友，不像研究报告；
- 多轮里能接住用户观点，也能不同意；
- 事实、解释、价值三层分开，不跪不硬顶；
- 聊天延迟可接受；
- 每阶段有 trace、评测和 git 回退点。

## 成功标准

- 三组多轮（黄药师/周伯通/郭靖）保持立场，无明显迎合或硬顶。
- 用户给新证据时，能说清“哪一点改、哪一点不改”。
- 不遗漏关键场景；不确定时敢说不知道。
- 第一轮 2～3 段，先判断 + 一个场景 + 一个钩子。
- 第一轮 ≤60s，追问 ≤90s；后续压到 ≤45s / ≤75s。
- 单轮 prompt 40k～80k，复杂轮不超过 120k。
- 复杂题工具 5～8 次，不超过 10 次。
- 每阶段固定 benchmark + 结果 + git tag。

## 非目标

- 前端
- Java 控制面 / 计费 / 配额
- 多书、多租户
- 向量库 / 知识图谱
- 通用 harness / 子 Agent 平台
- 强制联网、强制引用
- 照搬 DSH

## 阶段

| 阶段 | 内容 | 验收 | Tag |
| --- | --- | --- | --- |
| 0 | 基线：book memory、trace、对话规则、dialogue runner | 测试通过，仓库干净，基线报告 | `v0.2-baseline` |
| 1 | 聊天模式：首轮缩短、thinking 预算、首轮少工具 | 三组对话首轮 ≤60s，追问 ≤90s，质量不降 | `v0.3-chat` |
| 2 | 分歧强化：对话账本、4 类挑战 | 无明显迎合/硬顶，能说清改哪层 | `v0.4-disagreement` |
| 3 | 联网：2 道必须联网的题 | 联网只在需要时触发，不污染书内事实 | `v0.5-web` |
| 4 | 性能：reasoning tokens、LLM 轮次、上下文 | 首轮 ≤45s，追问 ≤75s，token 降 20% | `v0.6-perf` |
| 5 | DSH 对照：源码阅读 + 对比 | 3 条可借鉴、3 条不借鉴 | `v0.7-dsh` |
| 6 | 产品化决策：API/Java/前端最小竖切 | 决策文档 + 范围 | `v0.8-decision` |
| 7 | 会话基础设施：session log、goal/todo、compaction | 可恢复、goal/todo 记录、长对话压缩；质量/延迟不降 | `v0.9-infra` |
| 8 | 产品化边界：API/Java/前端 | 决策文档 + 触发条件 | `v0.10-scope` |
| 9 | 交互与证据：chat CLI、跨进程 resume、引文/来源护栏 | 可连续对话、可恢复；引文错误能重写；延迟仍达标 | `v0.11-chat` |
| 10 | 稳定性：对话/挑战/联网各 2 次 | 首轮/追问稳定，retry 率可控，挑战行为一致 | `v0.12-stability` |
| 11 | 按需 verifier：高强度事实校对 | 只改 contradicted，不改软整篇；默认关闭 | `v0.13-verify` |
| 12 | 轻量 claim-level 归属检查 | 抓“第X章 + 谁做了什么”；约 +4s/题；默认关闭 | `v0.14-claims` |
| 13 | 事实基准与检索升级 | 16 题 factbench，12/16 → 16/16；prompt/工具下降 | `v0.15-factbench` |
| 14 | Factbench 扩展与工具异常修复 | 22 题最终 22/22；raw tool XML 重试；场景卡补齐 | `v0.16-factbench2` |
| 15 | Factbench 2 次稳定性 | 44/44；记录成本与护栏触发率 | `v0.17-factstable` |
| 16 | V2 私人书房：任意小说上传 + React | 通用运行时、切章、profile、ask/research、流式、Lighthouse 100 | `v0.18-v2` |
| 17 | V2 两轮自检：引文列表、AskCard 其他、焦点与 SSE cancelled | 77 tests、浏览器自动化点击、真实流式、Lighthouse 100 | `v0.19-polish` |
| 18 | V2 产品复盘：agent 自己增删档案、界面去工程词、首次运行诊断 | 81 tests；偏好增删现场验证；引文误报修复 | `v0.20-reflection` |
| 19 | Responses 默认协议 + 过程面板 + LLM 限制审计 | 90 tests；两家 flash 真实流式；过程展开/折叠/刷新/停止/错误；默认 responses | `v0.21-process` |
| 20 | 整本书阅读 + 稳定前缀缓存 + 深度阅读进度 | 98 tests；逐章并行概写/断点续跑；真实缓存命中；浏览器进度/心跳测试 | `v0.22-deep-read` |
| 21 | 深度阅读恢复：小分组、并行合并、块复用、心跳、DeepSeek 工具路径 | 41 章恢复 63.6 秒；浏览器过程/心跳/缓存回归 | `v0.22.1-recovery` |
| 22 | Harness 第一阶段：650K token 预算、自动/手动压缩、上下文面板 | 107 tests；真实会话估算校准；浏览器面板；原始会话不删除 | `v0.23-context` |
| 23 | 知识层逻辑设计：Journal/Wiki/阅读先验 schema、状态机、选择算法 | 设计文档；接口伪代码；不改运行时 | 已完成 |
| 24 | Journal + 压缩交接：每轮记账、摘要锚点、压缩后 digest | 117 tests；真实会话落盘；旧 session 回填；删除会话同步清理；无 LLM | `v0.24-journal` |
| 25 | 知识层 substrate：Wiki/先验/探针的 JSONL 存储、状态流转、检索接口 | 128 tests；无 LLM；状态机/检索/digest；可从文件重建 | `v0.25-knowledge-substrate` |
| 26 | Librarian：手动触发，从 Journal + 原文抽取候选 Wiki/先验 | 138 tests；双 LLM（抽取+核对）；游标幂等；只写 candidate | `v0.26-librarian` |
| 27 | 阅读先验进化选择：3 候选、探针、适应度、晋升/归档、无先验基线 | 144 tests；真实 pilot 拒绝变慢候选；session 固定先验 | `v0.27-prior-selection` |
| 28 | 评测飞轮：探针回归、确定性检查 + 语义 judge、发布门禁 | 154 tests；真实 3/3；回退门禁 | `v0.29-harness` |
| 29 | SQLite 读模型 + FTS5 + 知识 API + 知识面板 + Wiki 启用 | 154 tests；中文检索；浏览器面板；Wiki 进入问答工具链 | `v0.29-harness` |

## 第二阶段：知识层与进化选择

详细设计见：

`docs/KNOWLEDGE_EVOLUTION_20261209-015317.md`

阶段 24 的具体实施计划见：

`docs/PLAN_24_JOURNAL_HANDOFF_20261209-020403.md`

阶段 25 的实现记录见：

`docs/STAGE_25_KNOWLEDGE_SUBSTRATE.md`

阶段 26 / 27 的实现记录见：

`docs/STAGE_26_LIBRARIAN.md`

`docs/STAGE_27_PRIOR_SELECTION.md`

阶段 28 / 29 的实现记录见：

`docs/STAGE_28_EVAL_FLYWHEEL.md`

`docs/STAGE_29_SQLITE_KNOWLEDGE_UI.md`

当前状态（2026-12-09）：

```text
Journal / Wiki / 先验 / 探针       已完成
手动 Librarian / 选择 / 评测       已完成
SQLite 读模型 / 知识 API / 面板    已完成
```

交接文档：

`docs/HANDOFF_20261209-041659.md`

下一周期计划（已入库，未执行）：

`docs/NEXT_PLAN_20261209.md`

顺序：

```text
Journal + 压缩交接
→ 知识层 substrate
→ Librarian 候选抽取
→ 阅读先验进化选择
→ 评测飞轮
→ SQLite
```

原则：

- 不做上传时全书小抄；
- 不做读者状态类记忆；
- 不做多用户、共享知识、业务反哺；
- Wiki 厚，检索用；阅读先验薄，注入用；
- 生成和选择分开；
- 允许没有先验；
- 原文、Journal、Wiki、先验都不被上下文压缩删除。

## Git 规则

- 只推 `main`；每阶段一个 tag。
- 每阶段结束：测试 → 阶段报告 → commit → tag → push。
- 不满意直接回到上一个 tag。
- 不提交 `.env`、`runs/`、语料、临时文件。

## 固定 Benchmark

1. 三组多轮：黄药师、周伯通、郭靖。
2. 四道单题：黄蓉出场、黄药师、郭靖约定、郭靖傻不傻。
3. 两道联网题：版本差异、网上说法核实。
4. 四类挑战：用户对/AI 错、AI 对/用户错、两边部分对、原文模糊。

指标：书友感、深度、事实准确、迎合率、固执率、分层能力、首轮时间、追问时间、tokens、工具次数。
