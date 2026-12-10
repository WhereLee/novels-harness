# DSH 源码索引

> 本页是导航，不是结论页。它把 wiki 里反复出现的 DSH package 映射到源码入口，方便逐条回查。
> 所有路径相对 `dsh-src` 根目录，commit `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。

## 1. 核心运行时

| 主题 | 源码入口 | 说明 |
|---|---|---|
| Session 类型/事件 | `packages/core/session/src/types.ts` | `SessionEventMap`、`SessionEvent`、`TurnEndReason`、`SessionHeader` |
| Session 实现 | `packages/core/session/src/session.ts` | `Session` 接口、append/deriveMessages/seq |
| Session surface | `packages/core/session/src/surface.ts` | `surfaceOp`、replacement、派生历史 |
| Session 校验 | `packages/core/session/src/validation.ts` | 事件/JSON/surface 校验 |
| Session fork | `packages/core/session/src/fork.ts` | fork seed/cut/marker |
| Session repair | `packages/core/session/src/repair.ts` | interrupted/forked synthetic closers |
| Session store | `packages/core/session-store/src/*.ts` | `ctx.sessions` 实现 |
| Session data seam | `packages/core/session-data/src/*.ts` | `SessionData`/persistence 之间的接缝 |
| Agent 接口 | `packages/core/agent/src/types.ts`、`runtime-types.ts`、`index.ts` | `Agent`/`AgentHandle`/registry |
| Agent loop | `packages/core/agent-loop/src/agent.ts` | turn/step 驱动 |
| Inbox | `packages/core/agent-loop/src/inbox.ts` | next-turn/next-step/claim/interrupted |
| Runtime context | `packages/core/agent-loop/src/runtime-context.ts` | runtime context snapshot |
| Assistant stream | `packages/core/agent-loop/src/assistant-stream.ts` | live stream frames |
| Scope | `packages/core/scope/src/*.ts` | scoped registration |
| System prompt | `packages/core/system-prompt/src/index.ts` | sections/contexts/tools/variables |
| Tool contracts | `packages/core/tools/src/contracts.ts` | `ToolDefinition`/execution types |
| Tool registry | `packages/core/tools/src/registry.ts`、`entries.ts`、`step.ts` | registry/scope/ToolStep |
| Tool pipeline | `packages/core/tools/src/pipeline.ts` | prepare/dispatch/complete/policy |
| Tool batch | `packages/core/tools/src/batch.ts` | parallel/exclusive/model order |
| Tool presentation | `packages/core/tools/src/presentation.ts` | UI card/replay |
| Native root | `packages/core/tool-registry-native/src/index.ts` | direct tools root |
| PTC root | `packages/core/tool-registry-ptc/src/index.ts` | `run_code` root |

## 2. 持久化与投影

| 主题 | 源码入口 | 说明 |
|---|---|---|
| Persistence seam | `packages/session/session-persistence/src/index.ts` | `SessionPersistence`/handle/flush |
| JSONL backend | `packages/session/session-persistence-jsonl/src/index.ts` | generation/format/read/write |
| JSONL lease | `packages/session/session-persistence-jsonl/src/lease.ts` | cross-process write lock |
| SQLite backend | `packages/session/session-persistence-sqlite/src/*.ts` | DB storage |
| Persisted data | `packages/session/session-data-persisted/src/*.ts` | SessionData + persistence |
| Checkpoint policy | `packages/session/session-checkpoint-policy/src/index.ts` | flush before model/tool |
| Projection seam | `packages/session/session-projection/src/index.ts` | `ProjectionDefinition`/registry |
| Projection cache | `packages/session/session-projection-cache/src/*.ts` | checkpoint/cache |
| Session query | `packages/session/session-query/src/*.ts` | cold reads/search/lineage |
| Session format | `packages/session/session-format/src/*.ts` | logical format/migrations |

## 3. LLM

| 主题 | 源码入口 | 说明 |
|---|---|---|
| LLM service/types | `packages/llm/llm/src/index.ts`、`types.ts` | `LlmRuntime`/`LlmAdapter`/`StreamChunk` |
| Message/content | `packages/llm/llm/src/message.ts`、`content.ts` | `Message`/`ContentBlock` |
| Request assembler | `packages/llm/llm/src/assembler.ts` | `BlockAssembler` |
| Retry policy | `packages/llm/llm/src/retry-policy.ts`、`packages/llm/llm-retry/src/*.ts` | retry/failover |
| DeepSeek adapter | `packages/llm/llm-deepseek/src/*.ts` | provider implementation |
| Token meter | `packages/context/token-meter/src/*.ts` | request measurement |

## 4. Context / compaction

| 主题 | 源码入口 | 说明 |
|---|---|---|
| System prompt | `packages/core/system-prompt/src/index.ts` | section/context assembly |
| Admission | `packages/core/system-prompt/src/admission.ts` | section admission/updates |
| Agent instructions | `packages/context/agent-instructions/src/*.ts` | AGENTS/context |
| Time context | `packages/context/time-context/src/*.ts` | time injection |
| Session reference | `packages/context/session-reference/src/*.ts` | cross-session reference |
| Compaction seam | `packages/compaction/compaction/src/index.ts` | `CompactionEngine` |
| Compaction basic | `packages/compaction/compaction-basic/src/index.ts` | pressure/overflow/region |
| Compaction pruner | `packages/compaction/compaction-tool-result-pruner/src/*.ts` | tool result pruning |
| Compact command | `packages/compaction/command-compact/src/*.ts` | `/compact` |

## 5. Subagent / orchestration

| 主题 | 源码入口 | 说明 |
|---|---|---|
| Subagent seam | `packages/subagent/subagent/src/index.ts` | registry/start/send |
| Subagent types | `packages/subagent/subagent/src/types.ts` | activation/result/provider |
| Subagent manager | `packages/subagent/subagent/src/manager.ts` | start/resume/dispose/send |
| Activation | `packages/subagent/subagent/src/activation.ts` | capacity/residency/result |
| Catalog | `packages/subagent/subagent/src/catalog.ts` | parent-owned child records |
| Depth | `packages/subagent/subagent/src/depth.ts` | maxDepth |
| Names | `packages/subagent/subagent/src/names.ts` | path/name rules |
| Control | `packages/subagent/subagent/src/control.ts`、`control-types.ts` | browser control |
| List children | `packages/subagent/subagent/src/list-children.ts` | descendant reads |
| Tool subagent | `packages/subagent/tool-subagent/src/*.ts` | delegation tool |
| Control tools | `packages/subagent/tool-subagent-control/src/*.ts` | send/interrupt/list/wait |
| Spawn provider | `packages/subagent/subagent-spawn-in-process/src/*.ts` | fresh child |
| Fork provider | `packages/subagent/subagent-fork-in-process/src/*.ts` | seeded child |
| Jobs seam | `packages/jobs/jobs/src/index.ts` | JobRegistry |
| Jobs local | `packages/jobs/jobs-local/src/*.ts` | in-process registry |
| Job tools | `packages/jobs/tool-jobs/src/index.ts` | job_output/list/kill |
| Team | `packages/team/agent-team/src/task-board.ts`、`journal.ts`、`projection.ts` | shared task DAG |
| Team tools | `packages/team/tool-agent-team/src/index.ts` | task tools |
| Workflow | `packages/workflow/workflow/src/index.ts`、`types.ts` | run/result |
| Workflow tool | `packages/workflow/tool-workflow/src/index.ts` | model tool |
| PTC workflow | `packages/workflow/workflow-ptc/src/*.ts` | engine |
| Goal | `packages/goal/goal/src/*.ts` | persisted goal |
| Todo | `packages/todo/tool-todo/src/index.ts` | whole-list todo |

## 6. API / client

| 主题 | 源码入口 | 说明 |
|---|---|---|
| Gateway | `packages/api/gateway/src/index.ts` | Remote dispatch |
| Stream protocol | `packages/api/gateway/src/stream-protocol.ts` | frame types |
| Stream server | `packages/api/gateway/src/stream-server.ts` | WS mux/backpressure |
| Session controller | `packages/api/session-controller/src/index.ts` | list/create/prompt/cancel/fork |
| History | `packages/api/session-controller/src/history/controller.ts` | event/projection pages |
| State | `packages/api/session-controller/src/state/controller.ts` | live state/wait |
| Control | `packages/api/session-controller/src/control.ts` | projection baseline/changes |
| Agent activation | `packages/api/session-controller/src/agent.ts` | resolve/resume/writer |
| Remote access | `packages/api/remote-access/src/*.ts` | access filtering |
| Client connection | `packages/client/connection/src/*.ts` | RPC/transport |
| Client web | `packages/client/web/src/*.ts` | boot/read model |
| UI chat | `packages/client/ui-chat/src/*.ts` | chat projection consumer |

## 7. Composition / host

| 主题 | 源码入口 | 说明 |
|---|---|---|
| app boot | `packages/boot/app-boot/src/index.ts` | profile/patch/loader |
| Profile | `packages/boot/app-boot/src/profile.ts` | profile resolution |
| Bundle base | `packages/bundle/base/cordis.patch.yml` | default composition |
| Preset | `packages/preset/agent-preset/src/index.ts` | agent composition |
| Cordis vendor | `vendor/cordis/src/*.ts` | Context/Service/Fiber |
| Loader vendor | `vendor/loader/src/*.ts` | entry tree |
| Host webserver | `packages/host/webserver/src/index.ts` | HTTP carrier |
| Sandbox | `packages/sandbox/sandbox/src/*.ts` | policy/execution |
| Guard | `packages/guard/*/src/*.ts` | tool guard |
| Skill | `packages/skill/*/src/*.ts` | skill loading |
| MCP | `packages/mcp/mcp-client/src/*.ts` | MCP tools/resources |

## 8. 使用方式

- 先看对应 wiki 页的结论表，再按本页路径打开源码。
- 任何 wiki 里的 `Evidence` 行都可直接用路径定位；行号可能随上游变动。
- 如果源码路径不存在，说明 DSH 版本/包结构变化；以本页 commit 为准重新定位。
