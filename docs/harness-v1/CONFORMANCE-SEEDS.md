# Conformance Seeds（每 V1 一个行为种子）

> `docs/开发404.md` 的强制产物。每个 V1 必须有 DSH 行为场景 + 非小说最小 fixture + 反例。
>
> 规则：验收看行为一致性，不看"代码看起来像 DSH"（wiki 16:556-564）。场景必须对应 DSH 源码 `path:line`，写进该 V1 的 `evidence.json`；只有 happy path 不算 conformance。
>
> V1-11 只做全量矩阵，不再承担唯一 conformance 点。

| V1 | Seed ID | DSH 行为场景（源码锚点） | 非小说 fixture | 必备反例 |
|---|---|---|---|---|
| V1-01 | C01 | typed event + append-only + surface append/replace + `sourceEventSeqs` 覆盖 shadowed + repair 两种 tool-call（`core/session/src/types.ts:274`、`surface.ts:317-352`、`repair.ts:157-194`） | 最小非小说事件序列（user → assistant → tool → end） | torn tail、未知事件、只读 cold read 不回写、关闭后操作、负参数、source 引用不存在 |
| V1-02a | C02 | 首 token 流式、connect/idle/retry-wait 取消、attempt 帧完整、usage 合成与去重、content filter / empty / malformed（`llm/llm/src/types.ts:488-508`、`llm-retry/src/index.ts:180-188`） | 非小说文本片段上的 fake/provider stream | 慢 header、半截 SSE、空 api_key、提前关闭 consumer、id-only tool delta |
| V1-02b | C03 | thinking/signature 回放、tool_use/tool_result 配对、usage 按字段合并、refusal 先发 usage、defer_loading 拒绝（`llm-deepseek/src/translate.ts:35-44/172-188`） | 非小说研究式问答 | message_delta 早于 start、重复 delta 覆盖 stop_reason、空 signature、跨路由 signature 串用 |
| V1-03 | C04 | registry 动态注册、JSON Schema 子集、exclusive batch 屏障、timeout/caller cancel 分流、approval fail-closed（`core/tools/src/contracts.ts:57-100`、`batch.ts:74-91/186-201`、`pipeline.ts:305-328`） | 非小说检索/计数工具 | 超长整数、-0.0、循环 JSON、hostile 字符串、post-render 取消、unknown tool |
| V1-04 | C05 | turn/step 状态机、inbox claim/return/steer/inject、cancel cause、maintenance/wakeDriver、结构化 `turn/end`（`agent-loop/src/agent.ts:52-60/168-207/271-284/385-414`） | 一本非小说短篇上的多步问答 | open turn crash、重复 claim、abort 后 latched wake、max-tokens sticky、无 step 硬上限的终止 |
| V1-05 | C06 | compaction/start durable 锁 + orphan、tool pairing 两端校验、shadow price 与 shrink、三条触发、checkpoint source（`compaction/src/region.ts:183-252/338-364/423-428`、`compaction-basic/src/index.ts:191-283`） | 非小说长会话超预算 | 并发压缩竞争、摘要不小于原 span、切断 tool pair、overflow retry generation 不前进 |
| V1-06 | C07 | 单 WebSocket mux 的 `open/item/end/cancel` 帧与 mux 流复用、generation 作废旧代次、seq 缺口 `readPage → replace`、新 baseline `accept` 前保留旧值、higher-seq-wins、纯 fold + `Object.is` 零工作、revision cache、principal seam（`api/gateway/src/stream-protocol.ts:7-17/235-258`、`api/gateway/src/client/journal-stream.ts:277-330`、`snapshot-stream.ts:67-84`、`session-projection/src/index.ts:84-104/937-955`） | 非小说会话的 mux snapshot/patch fixture | seq 缺口、旧 baseline 闪空、迟到旧数据覆盖新数据、跨代次串数据、未授权资源 |
| V1-07 | C08 | 浏览器端消费 mux 帧的 stream transport、generation 重置清空并重载 projection、旧 baseline 保留到 `accept`、`client_message_id` 对账、assistant stream revision、多标签 seq 同步（`api/session-controller/src/client/sessions/projection-store.ts:159-166/194-212`、`api/gateway/src/client/remote-stream.ts:118-147`） | 非小说会话的浏览器两标签流程 | 断流重连不重复气泡、无闪回、不回退到更早 cursor、重连后无空白帧 |
| V1-08 | C09 | activation 收据/spawn/fork、异步委派、completion notice idle/busy 分流、cancel 传播、list/send/interrupt/wait、catalog（`subagent/subagent/src/types.ts:56-74`、`manager.ts:1324-1339/1388-1392`、`tool-subagent-control/src/index.ts:148-159`） | 非小说"派一个只读研究子 Agent" | 父停止不误杀子、子失败不污染父、重复 child id、capacity/deepth typed error |
| V1-08b | C09（控制面增量，浏览器级） | 控制面读/写端点：list 读模型（catalog + subagentRun 投影）、prompt steer/queue、interrupt（user 权限 keepInbox）、错误矩阵、面板由投影驱动刷新（`tool-subagent-control/src/index.ts:148-159`、`manager.ts:1324-1339`） | 非小说"派一个只读研究子 Agent"的真实浏览器控制面（demo + in-app browser） | 跨根 prompt/interrupt 404、read-only write 403、ghost 404、closing 409、delivery 非枚举 400、未配置 404、停后 aborted 传播 |
| V1-09a | C10（运行时增量） | 注册/状态机 first-wins、owner fence 与 live 解析、每 owner 并发上限、ring 保留下 gap、model cursor + result 一次、pull pump 最终 drain、通知四档/wake 预算/去重、job_output/list/kill、孤儿恢复（`packages/jobs/jobs-local/src/index.ts:217-254/619-654`、`tool-jobs/src/index.ts:372-432`） | 非小说「全章统计长任务」的模块级 job 生命周期 | 跨 owner 读写 JOB_FOREIGN_SESSION、第 11 个并发 JOB_LIMIT_REACHED、kill 终态 already-finished、producer done 拒绝 failed、ring 超 cap lossy、预算耗尽 inject |
| V1-09b | C10（控制面） | jobCatalog 投影（EXTENSIONS.jobs v1）、合并名册（live+unowned、durable 补缺、未过滤去重、status 过滤）、非消费输出读、人工 kill（reason 保留、非模型 kill 仍通知、teardown 竞态 null）、/harness 面板（投影推送无轮询、两击 kill、增量输出、过滤/折叠）（`packages/api/job-controller/src/index.ts:76-129`、`rows.ts:26-49`、`observe.ts:55-87`、`client/ui-jobs/src/client/index.ts:93-114`） | 浏览器：页面重开 roster 仍在、kill 真正停止、输出查看 | 过滤不复活 live 旧态、foreign/unknown 404、durable-only 输出拒绝、kill 后 job:null 竞态 |
| V1-09 | C10 | job 状态机 + owner fence + output ring + kill + 通知去重 + 重启恢复（`jobs/jobs/src/index.ts:89-114`、`jobs-local/src/index.ts:619-654/661-684`、`tool-jobs/src/index.ts:415-432`） | 非小说长任务（如全章统计） | 跨 owner 访问、输出无限增长、kill 后通知、进程重启不伪 running |
| V1-10a | C11 | domain pack registry seam + 逐工具迁移 + 非小说 smoke 证明 core 通用 | 第二本非小说（代码/语料中未出现） | core import novel 类型检查、未注册工具执行、引用校验失败 |
| V1-10b | C12 | 影子写差异表逐项关闭 + 全量会话 transcript parity + cutover（`17-migration-saas.md:88/204-208`） | 全部保留会话 | 任一差异未关闭、指纹变化后旧引用仍指向新正文 |
| V1-11 | C13 | DSH 行为全矩阵 + 17 E2E + 崩溃/重启/多标签 + 首帧/首 token/长会话性能 + knowledge 无人值守探针/ book-scoped job 映射（`tests/test_harness_v1_11b_*.py`） | 真实长书 + 机械钟表史 smoke | 未解释的行为差异、性能超预算、denied 工具可见、job 跨 book 泄漏 |

## 每 V1 的填写要求

在 `docs/harness-v1/V1-xx-*.md` 的 `## 7b. Conformance seed` 中写明：
1. 本 V1 使用的 Seed ID；
2. 逐条场景的 `path:line` 与测试函数名；
3. 非小说 fixture 的位置；
4. 反例的测试结果；
5. 任何"未实现等价语义"的差异必须登记到 `DECISIONS.md`，不得写在 seed 里假装通过。
