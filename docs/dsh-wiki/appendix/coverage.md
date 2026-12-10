# 覆盖矩阵

> 目的：防止把“没读”说成“没有”。本页记录每个 package 的阅读深度、代表文件和排除项。
> 深度定义：
> - **核心深读**：该 package 的核心实现/类型文件逐文件阅读，结论有行级证据；外围 entry/辅助文件按需读。
> - **重点读**：读核心实现文件 + 关键类型，非核心分支按需引用。
> - **入口读**：只读 entry/README/类型，用于确认边界，不支撑细节结论。
> - **排除**：不在本次 harness 调研范围。

## 1. 覆盖总表

| Package | 文件数（非测试） | 行数（约） | 深度 | 说明 |
|---|---:|---:|---|---|
| `core` | 77 | 15.9k | 核心深读 | session/agent/loop/tools/prompt/scope 的主干 |
| `session` | 142 | 22.5k | 核心深读，重点读外围 | persistence/projection/checkpoint/query/format |
| `api` | 123 | 23.4k | 重点读 | gateway/session-controller/projection 接口 |
| `llm` | 88 | 15.5k | 核心深读，重点读 adapter | request/stream/retry/failure |
| `context` | 24 | 4.3k | 核心深读 | token meter/instructions/time/session reference |
| `compaction` | 20 | 2.7k | 核心深读 | engine/basic/pruner/command |
| `subagent` | 45 | 9.9k | 核心深读 | activation/manager/control/spawn/fork |
| `jobs` | 12 | 2.3k | 核心深读 | registry/local/tool-jobs |
| `team` | 12 | 1.3k | 核心深读 | task board/journal/projection |
| `workflow` | 16 | 2.2k | 核心深读 | workflow/tool/engine |
| `goal` | 15 | 2.4k | 重点读 | 状态机/round driver；不是第一阶段重点 |
| `todo` | 4 | 0.5k | 核心深读 | 小包，完整 |
| `boot` | 72 | 14.1k | 重点读 | app-boot/profile/loader 入口 |
| `bundle` | 12 | 1.4k | 入口读 | base patch 作为 composition 证据 |
| `preset` | 10 | 1.1k | 重点读 | agent preset/组合 |
| `host` | 36 | 5.1k | 入口读 | 只读 host 服务入口 |
| `sandbox`/`guard` | 25 | 4.1k | 重点读 | policy/approval 语义 |
| `skill`/`mcp` | 38 | 7.7k | 重点读 | 子能力挂载方式 |
| `storage`/`account`/`identity` | 27 | 4.4k | 入口读 | SaaS 边界参考 |
| `client` | 1451 | — | 排除 UI 细节 | 只读 projection/transport 相关类型 |
| `experimental` | 1095 | — | 排除 | 不作为主架构依据 |

> 文件数/行数由 production `.ts`（排除 tests/spec/dist）统计；不同包可能有生成文件，表中是近似值。

## 2. 深读文件清单（按页）

### 01/02 system & composition

- `packages/core/README.md`
- `packages/bundle/base/cordis.patch.yml`
- `packages/boot/app-boot/src/index.ts`
- `packages/boot/app-boot/src/profile.ts`
- `packages/preset/*/src/index.ts`
- `vendor/cordis` 的 Context/Service/Loader 入口
- `apps/web`/`apps/cli` composition 入口

### 03 session

- `packages/core/session/src/types.ts`
- `packages/core/session/src/session.ts`
- `packages/core/session/src/store.ts`
- `packages/core/session/src/fork.ts`
- `packages/core/session/src/repair.ts`
- `packages/core/session/src/surface.ts`
- `packages/core/session/src/validation.ts`
- `packages/core/session/src/seq-ranges.ts`
- `packages/core/session/src/known-event-types.ts`
- `packages/core/session-store/src/*.ts`

### 04 persistence/projection

- `packages/session/session-persistence/src/index.ts`
- `packages/session/session-persistence-jsonl/src/index.ts`
- `packages/session/session-persistence-jsonl/src/lease.ts`
- `packages/session/session-persistence-sqlite/src/*.ts`（核心路径）
- `packages/session/session-data-persisted/src/*.ts`
- `packages/session/session-checkpoint-policy/src/index.ts`
- `packages/session/session-projection/src/index.ts`
- `packages/session/session-projection-cache/src/*.ts`
- `packages/session/session-query/src/*.ts`（关键读取路径）

### 05 agent loop

- `packages/core/agent/src/types.ts`
- `packages/core/agent/src/index.ts`
- `packages/core/agent-loop/src/agent.ts`
- `packages/core/agent-loop/src/inbox.ts`
- `packages/core/agent-loop/src/runtime-context.ts`
- `packages/core/agent-loop/src/assistant-stream.ts`
- `packages/core/agent-loop/src/index.ts`
- `packages/core/scope/src/*.ts`

### 06 tools

- `packages/core/tools/src/contracts.ts`
- `packages/core/tools/src/registry.ts`
- `packages/core/tools/src/entries.ts`
- `packages/core/tools/src/pipeline.ts`
- `packages/core/tools/src/batch.ts`
- `packages/core/tools/src/step.ts`
- `packages/core/tools/src/presentation.ts`
- `packages/core/tools/src/schema.ts`
- `packages/core/tools/src/json-schema.ts`
- `packages/core/tool-registry-native/src/*.ts`
- `packages/core/tool-registry-ptc/src/*.ts`

### 07 context

- `packages/core/system-prompt/src/index.ts`
- `packages/core/system-prompt/src/admission.ts`
- `packages/core/system-prompt/src/projection.ts`
- `packages/context/token-meter/src/*.ts`
- `packages/context/agent-instructions/src/*.ts`
- `packages/context/time-context/src/*.ts`
- `packages/context/session-reference/src/*.ts`

### 08 compaction

- `packages/compaction/compaction/src/index.ts`
- `packages/compaction/compaction/src/types.ts`
- `packages/compaction/compaction/src/tool-pairing.ts`
- `packages/compaction/compaction-basic/src/index.ts`
- `packages/compaction/compaction-basic/src/region.ts`
- `packages/compaction/compaction-basic/src/summarizer.ts`
- `packages/compaction/compaction-tool-result-pruner/src/*.ts`

### 09 subagents

- `packages/subagent/subagent/src/types.ts`
- `packages/subagent/subagent/src/manager.ts`
- `packages/subagent/subagent/src/activation.ts`
- `packages/subagent/subagent/src/catalog.ts`
- `packages/subagent/subagent/src/control.ts`
- `packages/subagent/subagent/src/list-children.ts`
- `packages/subagent/subagent/src/depth.ts`
- `packages/subagent/subagent/src/child-agent.ts`
- `packages/subagent/tool-subagent/src/*.ts`
- `packages/subagent/tool-subagent-control/src/*.ts`
- `packages/subagent/subagent-spawn-in-process/src/*.ts`
- `packages/subagent/subagent-fork-in-process/src/*.ts`

### 10 orchestration

- `packages/jobs/jobs/src/index.ts`
- `packages/jobs/jobs-local/src/*.ts`
- `packages/jobs/tool-jobs/src/index.ts`
- `packages/team/agent-team/src/task-board.ts`
- `packages/team/agent-team/src/journal.ts`
- `packages/team/agent-team/src/projection.ts`
- `packages/team/tool-agent-team/src/index.ts`
- `packages/workflow/workflow/src/types.ts`
- `packages/workflow/workflow/src/index.ts`
- `packages/workflow/tool-workflow/src/index.ts`
- `packages/goal/goal/src/*.ts`
- `packages/todo/tool-todo/src/index.ts`

### 11 API/client

- `packages/api/gateway/src/stream-protocol.ts`
- `packages/api/gateway/src/stream-server.ts`
- `packages/api/session-controller/src/index.ts`
- `packages/api/session-controller/src/history/controller.ts`
- `packages/api/session-controller/src/state/controller.ts`
- `packages/api/session-controller/src/agent.ts`
- `packages/session/session-projection/src/index.ts`
- `packages/client/connection/src/*.ts`（RPC/stream 边界）
- `packages/client/web/src/*.ts`（read-model 边界）

### 12 LLM streaming

- `packages/llm/llm/src/types.ts`
- `packages/llm/llm/src/index.ts`
- `packages/llm/llm/src/assembler.ts`
- `packages/llm/llm/src/retry-policy.ts`
- `packages/llm/llm/src/error.ts`
- `packages/llm/llm-retry/src/*.ts`
- `packages/llm/llm-deepseek/src/*.ts`（流式/usage/finish 路径）

### 13 current project

- `src/bookfriend/server.py`
- `src/bookfriend/agent.py`
- `src/bookfriend/session.py`
- `src/bookfriend/sessions.py`
- `src/bookfriend/turns.py`
- `src/bookfriend/tools.py`
- `src/novel_harness/llm.py`
- `src/bookfriend/internal_auth.py`
- `web-next/src/features/chat/BookPage.tsx`
- `web-next/src/features/chat/useTurnStream.ts`

## 3. 明确未覆盖

| 范围 | 原因 |
|---|---|
| `packages/client/ui-*` 的视觉组件 | 目标是 runtime/read-model，不是 UI 组件库 |
| `packages/experimental/**` | 实验特性，不作为主架构依据 |
| `packages/browser-use` / `computer-use` / `office-kit` | 书友不需要，且不改变核心 harness 语义 |
| `packages/acp` / `subagent-codex` / `subagent-claude-code` / `subagent-dsh-sdk` | 外部 coding backend；只引用 provider seam，不分析协议实现 |
| `packages/ssh` / `terminal` / `lsp` / `shell` | 代码工作区能力；书友没有对应领域 |
| `packages/client` 的完整 CSS/组件树 | 前端重写会重新设计，不逐文件复刻 |
| 全部 tests/spec/benchmark | 证据以 production source 为准 |

## 4. 证据审计

正式页面发布前必须运行：

```bash
python docs/dsh-wiki/tools/verify_evidence.py
```

检查项：

- 每个 `**Evidence**` 路径存在；
- 行号范围在文件内；
- 代码块首行能在对应行号附近找到；
- 每个“结论摘要”行有证据；
- 没有 README-only 的 implementation claim。

（脚本在最终审计阶段加入。）
