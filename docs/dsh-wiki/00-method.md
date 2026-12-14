# 00 · 方法、范围与证据规则

本目录不是 DSH 的使用教程，也不是把 DSH 的 README 翻译一遍。它是对 DSH 生产源码的一次结构化考古：先确认每个子系统由哪些文件实现，再把实现事实串成架构结论，最后把结论映射到当前项目。

## 1. 固定研究对象

| 项 | 值 |
|---|---|
| 源码根 | `C:\Users\lrs\Desktop\btxt\dsh-src` |
| Git commit | `da0d9842537f4ce472691d53ad9467eaa5a0b0a8` |
| 版本线索 | `0.2.3-alpha.4`（release merge） |
| 文档目标 | 对齐 DSH 的 agent harness 语义，服务当前项目重构 |

所有引用都相对于 `dsh-src` 根目录。引用格式：

```text
packages/core/session/src/session.ts:31-41
```

行号对应上述 commit；如果 DSH 源码更新，行号可能漂移，但路径和代码片段仍可用于重新定位。

## 2. 覆盖范围

### 2.1 深读范围（生产源码）

- `packages/core/*/src/**`：session、session-store、agent、agent-loop、tools、tool-registry-native、tool-registry-ptc、system-prompt、scope、agent-default-model、agent-tool-presentation
- `packages/session/*/src/**`：checkpoint、persistence、projection、query、format、stats、title、outline、working-directory
- `packages/api/*/src/**`：gateway、session-controller、job-controller、workspace-controller
- `packages/llm/llm/src/**`、`llm-retry`、`llm-deepseek` 的请求/流式/错误路径
- `packages/context/*/src/**`：token-meter、agent-instructions、time-context、session-reference
- `packages/compaction/*/src/**`：compaction、basic、tool-result-pruner、command-compact
- `packages/subagent/*/src/**`：subagent、tool-subagent、tool-subagent-control、spawn、fork
- `packages/jobs/*/src/**`：jobs、jobs-local、tool-jobs
- `packages/team/*/src/**`：agent-team、tool-agent-team
- `packages/workflow/*/src/**`：workflow、tool-workflow、workflow-ptc
- `packages/goal/*/src/**`、`packages/todo/tool-todo/src/**`
- `packages/boot/*/src/**`、`packages/bundle/base/cordis.patch.yml`、`packages/preset/*/src/**`
- `packages/sandbox/*/src/**`、`packages/guard/*/src/**`、`packages/skill/*/src/**`、`packages/mcp/mcp-client/src/**`
- `apps/web`、`apps/cli` 的 composition/entrypoint 代码

### 2.2 只读接口/投影的范围

- `packages/client/**`：只读 session projection、transport frame、read-model 类型；不逐页分析 UI 组件。
- `apps/web` UI 组件：只在解释“服务端投影如何变成前端状态”时引用。
- `vendor/cordis`、`vendor/loader`：只读 composition 所需的 service/lifecycle 机制，不分析 vendor 的全部实现。
- `packages/experimental/**`：只在与核心 lifecycle 直接相关时引用；不作为主架构结论的依据。

### 2.3 明确排除

- 全部 `tests/**`、`*.spec.ts`、`*.e2e.ts`、benchmark、snapshot 文件。
- 生成的 catalog、翻译文件、品牌资源、website 内容。
- `packages/client` 的视觉组件、样式和交互细节。
- DSH 的外部 coding backend 的完整协议实现（ACP/Codex/Claude Code）；只在 provider seam 处引用其接口和 lifecycle 差异。

排除不是因为它们不重要，而是因为本 wiki 的目标是 **harness 运行时语义**，不是复刻 DSH 的全部产品面。凡是被排除的边界，都会在 `appendix/coverage.md` 中明确写出，避免把“没读”说成“没有”。

## 3. 证据等级

每条结论必须属于以下两类之一：

### A. 实现事实（必须有 DSH 源码片段）

例如：

> `Session.append` 在写入前验证事件和 surface 元数据，绝不把坏事件留到持久化后端。

必须附：

**Evidence** `packages/core/session/src/session.ts:131-179`

```ts
append(inputs: readonly SessionEventInput[]): readonly SessionEvent[]
append<T extends SessionEventType>(
  type: T,
  data: SessionEventMap[T],
  ...opts: T extends SurfaceEventType ? [opts: SurfaceIntent<T>] : []
): SessionEvent<T>
```

### B. 解释/判断（必须标注）

例如：

> 这意味着 DSH 把“事件合法性”放在 append 边界，而不是交给存储后端。

这类句子必须标注 `【判断】`，并紧邻其依据的实现事实。判断不能单独出现。

## 4. 页面结构

每个正式页面使用相同的骨架：

```text
# 编号 · 标题
> 本页回答的问题 / 范围 / 依赖页面

## 1. 结论摘要
| # | 结论 | 证据 |

## 2. 机制
### 2.1 ...
【实现事实】...
**Evidence** `path:line-line`
```ts
...
```
【判断】...

## 3. 与其他子系统的连接
...

## 4. 对当前项目的含义
...

## 5. 未决问题 / 限制
...

## 6. 本页读过的文件
- ...
```

`结论摘要` 中的每一行都必须能落到正文的 Evidence 块。没有证据的结论不进入摘要。

## 5. 写作纪律

1. **先读源码，再写结论。** README 只用于找入口，不作为实现事实的依据。
2. **每条结论至少一个片段。** 一个片段可以支撑多条紧密相关的结论，但不能用一个片段支撑整页。
3. **区分 DSH 行为与我们的选择。** “DSH 这样做”与“我们应该这样做”必须分开写。
4. **不把 DSH 的平台选择当成唯一正确答案。** Cordis、profile/bundle、多进程、外部 backend 都要写清“它解决什么问题、代价是什么、我们是否采用”。
5. **所有跨页引用使用相对链接。** 例如 `[Session](03-session.md#append)`。
6. **所有“当前项目”结论也必须有当前项目源码片段。** 本 wiki 的对齐页不能让 DSH 证据替代本仓库证据。
7. **不隐藏未读范围。** `appendix/coverage.md` 记录每个 package 读了哪些文件、哪些没读、为什么。

## 6. 阅读顺序

第一次读：

1. `01-system-map.md` — DSH 的整体分层和包地图
2. `03-session.md` — 唯一事实来源
3. `05-agent-loop.md` — turn/step 如何驱动
4. `06-tools.md` — 工具如何被治理
5. `07-context.md`、`08-compaction.md` — 上下文如何组装和压缩
6. `09-subagents.md`、`10-orchestration.md` — 多 Agent / jobs / team / workflow
7. `11-api-client.md` — 服务端投影如何到前端
8. `15-current-gap.md` — 当前项目差距
9. `16-target-architecture.md`、`17-migration-saas.md` — 目标与迁移

只想看结论：`01-system-map.md` 的摘要 + `15-current-gap.md` 的 P0 表 + `16-target-architecture.md` 的不变量表。

## 7. 与旧文档的关系

- `docs/DSH_SUBAGENT_GAP_REPORT.md` 为子 Agent 专题草稿，已随历史文档清理删除（fc0293d）；其结论由本目录的 `09-subagents.md` 以源码证据取代。

- `docs/DSH_COMPARISON.md` 是早期的高层对照，保留为历史记录；本目录是正式调研。
