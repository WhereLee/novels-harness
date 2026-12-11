# 历史审查记录（HISTORY）

> **仅作历史参考，不作为当前事实依据。** 当前唯一计划入口是 `docs/开发404.md`（修订版）。
>
> 本文件从原 `开发404.md` §9 迁入，避免长篇历史叙述稀释 agent 注意力。原文档中的完成程度声称未经本次审查全盘采信；代码事实以当前仓库与 DSH 源码 `da0d9842...` 为准。
>
> **编号说明**：本文件中的 V1-08 = JobRegistry、V1-09 = Subagent activation 为**旧编号**。修订版 404 已对调：V1-08 = Subagent activation、V1-09 = JobRegistry。

## 1. 四件事（V1-01 复盘）

1. wiki 不一定是错的，旧实现更可能是错的；每个 V1 文档必须写清"wiki 主张 vs 源码核对结果"。
2. 验收必须包含真实边界，不只是 happy path（torn tail、未知事件、两种 repair、只读打开、lease 竞争、surface replace、source 引用完整性）。
3. 文档中的源码证据要写精确行号并记录漂移。
4. V1 完成不等于下一个 V1 自动开始。

## 2. V1-01 审查发现（初始提交 `6a11177`，修复 `f2c4f9f`）

6 个问题已修复：只读 cold read 内存补 closers；surfaceOp 编码对齐（append 字符串 / replace `{op,startSeq,endSeq}` / `sourceEventSeqs` 顶层）；`append_committed` 先 probe 再写；FrozenDict/FrozenList 深层冻结并拒绝非 JSON；sourceEventSeqs 完整性统一校验；handle 关闭检查与负参数拒绝。

本次独立审查补充的非阻塞项：`Session.read_events()`/`event_at()` 关闭后仍可读（修复只在 handle 层）；预冻结 `FrozenDict` 可绕过 JSON 校验；`from_record` 静默 `int()` seq；source 引用"存在性"无测试断言；torn tail 遇尾随空行退化为 fail-closed；`list()` 遇单个坏会话整体失败。

## 3. V1-02a 审查发现

自审 10 项 + 独立审查阻塞项（**文档写"6 项"但实际列出 7 条——计数错误**），全部可在源码定位并有测试断言：chunk yield from、read1、idle timeout、provider_info、空 replace、retry 取消、stream serializer、空 key fail-closed、关闭内层 iterator、SSE 边界；usage 合成与去重、connect 取消 worker thread、attempt framing 等。

非阻塞/文档问题：`CallFrame` 类型标注与契约漂移；`read1` 回退分支仍是缓冲 `read`；文档计数 6/7 矛盾；恢复快照全量数混用 577 vs 508。

## 4. V1-02b 审查发现

第一轮 4 项、第二轮 4 项阻塞项均已修复，第三轮无阻塞项；本地 `RUN_LIVE_LLM=1` 实跑真实端点 4 passed。

非阻塞/流程问题：`common.py` 错误分类行为变更缺 02a 在带内回归；"三轮独立审查"在 git 里只有一个 feat 提交 `eee3029`，无逐轮 fix commit；live smoke 默认 skip、CI 不覆盖；live 断言偏弱；MiMo 默认 base URL 为陈旧值；§13.3 自承 9 条代码级残留，未见后续 V1 承接。

## 5. V1-03 审查发现

六轮共 22 个阻塞项（7+3+2+4+4+2，加总自洽）均已修复，69 passed、全量 646+4、ruff clean。

非阻塞/流程问题：`test_schema.py:132-135` 深层 JSON 测试为 `try/except: pass` 无断言（**测试假阳性，代码本身正确**）；六轮全在单个提交 `e62f5f7`，过程不可从 VCS 复核；`failure_result` 的 name 未 exact-str 化；presenter 可能被调用两次；Python 3.10 路径无测试。文档自身矛盾：§12.5 把某 timeout 测试列为已测，§12.6 又说实际不存在。

## 6. 证据链问题（本次审查新增）

- wiki Evidence 逐条核对（约 800 条）：**无事实造假**，但有约 16 处行号区间漂移（集中在 `04-persistence.md` 11 处，`13-security-runtime.md` 1 处，09/10/12/06 若干散文措辞错位）。
- `verify_evidence.py:96-107` 用 `any(candidate in window_lines)`，"0/0/0/0"不能证明行号精确；脚本只扫 wiki 不扫 `docs/harness-v1/*.md`；`page_without_evidence` 不进退出码。
- 审查轮次、阻塞项数量、复审收敛均只能靠文档自述（02b/03 尤其明显）；全量测试数 401→508→577→646 增量自洽，但恢复快照混用阶段时点。

## 7. 接线状态（本次审查确认）

V1-01~03 的 harness 代码只被自身测试 import；生产路径 `server.py → agent.py → turns.py / novel_harness → web-next` 完全绕开。旧系统已有 compaction、SSE/Last-Event-ID、临时 job dict，所以"未开始"只指新 harness 侧。当前最大架构风险是**双轨并存**：新骨架已写、旧骨架仍在收功能，而删除清单在修订前无 V1 承接（现由 `DELETE-LIST.md` + V1-10b 承接）。

## 8. V1-04 审查发现（2026-12-11，实现 `250a416`，修复 `25396a8`/`b5c5198`）

第一轮独立审查 3 阻塞 + 6 非阻塞：abort 时预取屏障重复 `tool/call`；Session/inbox 并发 append 丢 seq；`replayState` 未进 durable `assistant/message`；pre-step checkpoint 缺失、跨队列重复 id、resume anchor 不可达、turn-stopping 缺失、disposed latch 失效、取消误报 error / on_start 造未配对结果。

第二轮 9 项全部 `fixed_verified`、verdict `zero_blocking`，但新增 R1（恢复写预测 seq 被并发写击穿）与 R2（屏障预取顺序偏离 DSH）；修复后第三轮 R1/R2 `fixed_verified`，又抛 R3（双重恢复故障掩盖原始 step error，DSH 用 AggregateError）与 R4（gate 计数滞后）；R3 聚合原始错误、R4 刷新计数后收敛。全量 679 passed、ruff clean、证据审计 1064 条 0 漂移。

非阻塞/承接：`request/header{reason:"series"}` 与 maintenance dispose-race 回归由 V1-05 关闭（D-24 / review-ledger round 2 N5）；生产路径仍未 import harness，双轨状态由 V1-10b 结束。

## 9. V1-05 审查发现（2026-12-11，实现 `5155fc8`，修复 `eb3bade`/`ea6b45e`/`b2084a5`）

四轮独立审查。round 1：B1 system admission 晚于 claimed 消息导致 user→system 非法；B2 replace 追加尾部；B3 pair 切分直接拒绝；B4 admission 不收敛；B5 end-seed 不清锁。修复 `eb3bade` 后 round 2 全部 fixed，但 splice 修复引入 N1 blocking：meter fold 顺序与 surface 不一致，二次压缩失效。`ea6b45e` 修复 fold 后 round 3 又暴露 R3-B1/B2：`shadowedRange` 与 `SurfaceOp` 仍按数值区间，保留尾部压缩后位置 span 数值倒置被拒。`b2084a5` 全面位置化后 round 4 `zero_blocking`；R4-N3/N4 随后修复，R4-N1/N2 与 N5 记录为文档化偏差（admission full-snapshot、summarizer tools 透传、auto 错误包装）。

过程教训：surface 原语从 append-at-tail 改为位置 splice 后，所有 `start<=seq<=end` 假设都是隐患；范围端点必须按位置解析。全量 754 passed、4 skipped、ruff clean、证据审计 1141 条 0 漂移、wiring smoke pass。

## 10. V1-06 审查发现（2026-12-11，实现 `8e9e1bd`，修复 `ac51d4e`/`69e23e4`/`a34a66b`/`51530bf`/`32f5f6b`）

五轮独立审查。round 1：B-1 awaiting_accept 期间代次比较错误；N1-N9（accept 基线、wire patch 校验、FastAPI 生命周期、unary 授权、契约错误表、session_list seq、open.keys、D-07 callView 未落 record）。`ac51d4e` 修复后 round 2 暴露 F-1/F-2：emit 把多事件合并成 session seq 的 item，客户端把每次多事件推送误判为缺口；且只有入站 frame 才触发 emit，空闲流无推送。改为每 committed seq 一个 item + Session append 订阅推送（`69e23e4`）。round 3 又发现 R3-1：unary repair page 缺少 streamId/generation，客户端无法应用；`a34a66b` 修复并补齐 fixture 可应用性等 R3-2..R3-7。round 4 发现 R4-1：过滤 keys 的 repair page 会静默漏 key；`51530bf` 强制 repair 覆盖 applied 全部 key，并修 epoch、unregister end、旧代次 end/error 等 R4-2..R4-9。round 5 `zero_blocking`；R5-1..R5-8 在 `32f5f6b` 修复或文档化。

过程教训：投影 delta 流的 seq 连续性必须由服务端逐 seq 发帧保证，不能把多事件合并后仍按"缺口必 repair"要求客户端；repair page 的完整性必须用 key 覆盖闭环，而不是只看 seq；推送必须由 durable append 事件驱动，不能依赖客户端轮询或入站 frame。全量 804 passed、4 skipped、ruff clean、证据 1161 条 0 漂移、C07 50 passed、脚本与真实浏览器接线均 pass。

## 11. V1-07 审查发现（2026-12-11，实现 `1c0bb7e`）

三轮独立审查。round 1：B1 repair 请求与重连竞争（晚到 repair 可能 fail 或把 awaiting_accept 推成 live）；B2 两标签/生命周期声明缺少 transport 级测试（原测试只把同一 patch 喂给两个 store）；N1-N11（generation 校验为 URL 自洽、baseline 落后 cursor、carrier-lost 双定时器、草稿去重文档漂移、死代码、demo 端口、cancel/finish 竞争、submit 异常、SPA 路径穿越、ask 按钮越权、负例缺失）。第一轮修复后 round 2 仍 `blocking_open`：socket 身份缺失可让旧 socket 的 late open 复活 terminal runtime；reconnecting 窗口 item 可推进 cursor 使新 baseline 被判 stale；旧 accept 定时器可在新 open 后提前接受新 baseline。修复为 socket 捕获比较、非 live 状态忽略 item、repair epoch + 状态/generation 双重校验、accept 定时器在 open/close/fail/accept 清理、重复代次 open 显式失败、较新代次替换 staged baseline。round 3 `zero_blocking`；R3-1..R3-4（late event/timer 清理测试、dispose 清理在途 repair、accept 窗口 end/error 代次、后端重启 stale open 显式失败）随后补齐。

过程教训：客户端状态机必须把"连接代次、socket 实例、repair epoch、accept 定时器"当作同一组生命周期资源，任何一个晚到回调都要先验证仍属于当前代次；"before accept 保留旧值"必须与"重连窗口不推进 cursor"同时成立，否则新 baseline 会被自己推进的 cursor 判为过期；多标签/生命周期声明必须有 transport 级可失败测试，浏览器证据不能替代 CI。全量 804 passed、4 skipped、ruff clean、证据 1179 条 0 漂移、C08 53 passed、web suite 59 passed、build/lint pass、两标签浏览器 trace pass。

## 12. V1-08a 审查发现（2026-12-11，实现 `2c4297d` + 修复 `d14871e`）

三轮回审查。round 1：四个阻塞——输出折叠取首条 assistant 消息（DSH 取最后非空）、冷恢复纪元未置 `accepted` 导致父收不到通知、watcher 在晚到 steer claim 后仍可结算运行中的子、dispose 无条件置 `cleared_input` 把 completed 降级 aborted；另有 8 项非阻塞（descriptor 严格 fold、恢复 toolFilter、send/结算竞争、omitClosing 残留、structured 最后 result、interrupt closed、diagnostic 内容、名字路径）。round 2 复查 B1-B4 已修，但发现 round-1 N4 只修一半：`omitClosingText` 只置不清，且结算复核未看发送目标与后续输入 claim——子发 sibling 后回答、或收到父回复后回答，关闭文本会被错误省略并附带虚假"已发送"说明。修复为每次成功 send 按目标重设（仅直接父为真）+ `user/message` 出现在最后一次 `tool/call` 之后视为已 claim（runtime-context 除外），并把 settle 等待超时改为 typed `ACTIVATION_CLOSING`。round 3 逐条对照 DSH `manager.ts:1107-1115/588-604` 验证等价，`zero_blocking`；两个关闭文本测试经变异验证分别钉住两项修复，另补 descriptor/未知名字/超时测试并消除脚本注册竞态。

过程教训：通知省略（omitClosingText）是"发送目标 + 最后动作 + 是否 claim 新输入"的三元状态，不能用单一标志或最后工具名近似；恢复纪元必须像新纪元一样置 `accepted`，否则结算通知会静默丢失；watcher 的结算判断必须在与投递相同的锁内复核运行状态，否则晚到 steer 会被结算吞掉；任何"降级 stop reason"的条件都要以真实未跑输入为准（inbox pending），不能无条件降级。全量 837 passed、4 skipped、ruff clean、证据 1244 条 0 漂移、demo 13 checks。

## 13. V1-08b 审查发现（2026-12-11）

三轮回审查。round 1：1 项阻塞——`POST /subagents/interrupt` 解析名字后直接以 user 权限中断，未校验目标属于本根树，跨根中断返回 200 并真的中止了另一棵树的孩子、ghost 名字也返回 200；修复为按根 `list_descendants` 做树成员校验，非成员 404 `AGENT_NAME_NOT_FOUND`，并补跨树 prompt/interrupt、ghost interrupt 测试。另有 9 项非阻塞（未映射错误码回退 400、listener 异常静默、测试缺口、面板 cursor 逐 seq 刷新、文档计数漂移、授权先于 NOT_CONFIGURED、delivery null/0 被强制 steer、tree_authorizer 文案、orphaned 按 turn interrupted 判定）。round 2 验证 B1 关闭（命名空间/跨根探针矩阵），`zero_blocking`；9 项非阻塞（泛化 500 分支不可达、授权顺序与孤儿判定未固定、demo gate 运行截断浏览器 trace、文档 7b/字段/断点漂移、面板切换会话时旧去抖定时器可覆盖新列表、面板 DOM 无自动化覆盖）。round 3 复跑并做变异检查：856 passed/4 skipped、ruff、web 64、demo 15/15、committed trace 字节不变；确认 R2-B 已固定、B1 仍然关闭，但 R2-A（catch-all）与 R2-C（孤儿夹具）变异后测试不失败——R2-C 的夹具悬空 `turn/start` 会让 repair 补发 interrupted 的 `turn/end`，两种派生恰好一致；补 `test_unexpected_errors_map_to_500` 与平衡 `turn/end` 夹具后两者可判别。

过程教训：HTTP 是 user 权限中断的唯一成员校验点，运行时 user 分支不会替调用方检查树归属；list 读模型与 mux 投影必须同源（子会话 subagentRun 投影），否则面板与 API 会各说各话；测试夹具本身的事件平衡性会决定判定的判别力——孤儿恢复测试必须让 turn 标志与孤儿标志可分离；"兜底分支"只有用注入异常测试才真实存在。全量 857 passed、4 skipped、ruff clean、证据 1298 条 0 漂移、web 64 tests + build/lint、demo 15 checks、真实浏览器 6 项检查（trace 62.7KB、Console 0）。

## 14. V1-09a 审查发现（2026-12-11）

三轮回审查。round 1：2 项阻塞——通知 fitter 拿到的是 `public_job` 快照，`outputLimitBytes` 被剥掉，DSH 的字节上限从不生效（探针 limit=40 仍发出 172 字节，摘要四档降级成为死代码）；first-wins 测试在 gate 打开前就快照了事件列表，晚到 producer 的第二条 `job/settled` 从未被观察，变异存活。8 项非阻塞/nit：teardown 不发 `stopping`、`spec.run` 在 registry 锁内执行（starter join 追加输出的 producer 会死锁）、settle-trim/pump 最终 drain/released∧awaited 未固定、`timeout_ms` 接受 inf/nan、文档与 evidence 锚点漂移、claimed notice 的 `_pending` 残留。round 2 验证 F1-F10 关闭、变异矩阵 a-g 全 CAUGHT，`zero_blocking`；但新发现四个并发缺陷：起步预约在提交前释放（limit=2 探针出现 3 个活跃）、start 与 dispose_owner 竞争可让退役 owner 的 job 提交成功、失败提交在锁内调用 producer cancel、kill/teardown 的 `stopping` 可能在 `settled` 之后才发出。修复为预约跨提交+提交复核 live owner+锁外 cancel+状态锁内发布 stopping；两枚新 pin 经变异验证。round 3 复跑 903 passed、kill/settle 200 次锤击 0 次序违规、start-vs-dispose ×25 全部拒绝；R3-F1（N1 测试判别性不足）与 R3-F2（dispose_all 先快照后置位）修复后变异 CAUGHT，R3-F3（force-fail 无 stopping）接受为 nit。

过程教训：通知文本是"原始视图 + producer 上限"的函数，任何为了模型安全剥字段的快照都不能反向喂给通知 fitter；并发原语（预约、退役 owner、锁外 cancel、事件次序）必须各有可失败的探针，锤击与窗口探针比静态断言更能暴露次序问题；测试里"快照过的列表"是变异检查的天敌。全量 905 passed、4 skipped、ruff clean、证据 1327 条 0 漂移、demo 19 checks。

## 15. V1-09b 审查发现（2026-12-11）

三轮回审查。round 1 判 blocking_open：status 过滤把 live job 的旧 durable 状态复活（seen 集从过滤后的 live 列表构建，stopping 的 job 以 running durable 行重现）、inherited 守卫与 output 未知/foreign 映射均无判别性测试（删守卫/全映射为 JOB_OUTPUT_UNAVAILABLE 两个 mutant 存活），另有 kill 写权限、重复注册判别性、文档漂移与面板 nit。修复：seen 从未过滤 live 集构建、inherited 真折叠（0 基 seq + inherited）、output 404 断言、只读 authorizer pin、重复注册换载荷；round 2 确认 F1-F7 关闭、12 项变异矩阵全 CAUGHT，但发现残余文档漂移、durable-only 行输出提示、kill teardown 竞态 job:null 无钉、durable status 过滤无钉、STATE 注记与重复 data 属性。修复后 round 3 以 M1-M13/N1-N5/R2 pins 累计矩阵复核，除两个等价 mutant 外全部 CAUGHT，仅 3 nit（浏览器相位标注、按钮名/未注册会话错误码措辞、面板判定缺自动化钉），抽取 jobRowObservable/jobRowKillable 并单测后收口。

过程教训：去重集合必须在过滤前的全集上构建，否则「显示过滤」会把旧状态借尸还魂；投影守卫与错误码映射要各有一枚可失败的变异探针；UI 条件分支（可观察/可 kill）应下沉为纯函数单测，否则组件测试缺位时变异无声存活；浏览器产物的相位标签（gen/seq）必须与实际采集顺序一致。

## 16. V1-10a 审查发现（2026-12-11）

三轮回审查。round 1 判 `blocking_open`：`tool_order` 与 `AgentOptions.tool_filter` 相撞时 assemble 直接抛错（DSH 允许已注册但被 restriction 裁掉的工具缺席，`system-prompt/src/index.ts:283-295`；V1-10b 的 depth 过滤会裁掉 `research`），另有第二 mount 覆盖 `tool_order`、context 冲突无测试、unmount 恢复测试非判别、哨兵只覆盖单工具、纯度守卫的相对 import 绕过、文档漂移/STATE 重新格式化等 11 项。修复为 `assemble(known_names=...)`（loop 传全 registry 名称）、`tool_order` 重复名拒绝、每 prompt 的 mount ownership（id+weakref，RLock）与失败回滚释放、context 冲突/GC 清理/全 11 工具哨兵/相对 import 解析等判别测试；round 2 `zero_blocking`，新发现 6 项 nit（schema 参数、回滚释放、included 冲突、锁未真正使用、文档、guidance-only needs_prompt）全部修复；round 3 `zero_blocking`，补 overlap 检测（无锁探针 overlap=True，20/20 有锁稳定）、GC 身份校验，并记录本地不实现 DSH `<unlisted-tools>` rest 标记。

过程教训：`toolOrder` 是"已注册"而不是"本步可见"的排序，装配时必须把 registry 全集作为 knownNames 传入，否则任何 per-agent 工具过滤都会让 prompt 组装崩溃；`tool_order` 这类全局可变量必须带 ownership 与回滚，否则失败 mount 或第二次 mount 会静默丢配置；测试并发原语要么构造可观测的 overlap 信号，要么承认不可判别——"多线程跑一遍"不是变异探针；迁移 parity 可以用"旧实现 exec + 差分输入"在测试期一次性扫 58 个用例，比逐条读代码可靠。全量 956 passed、4 skipped、ruff clean、证据 1351 条 0 漂移、demo 18 checks、web 73 tests + build/lint。
