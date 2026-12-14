# 证据：代码 wiki 风险发现提取（五批次）— 2026-12-14

- 方法：docs/wiki/pages/ 共 547 页（547/547 校验通过），按 docs/wiki/.batches/ 20 个批次分派 5 个独立只读子代理逐页提取"风险与边界"小节及关键实现中的明确缺陷；每条发现带源码行锚。
- 核实等级：batch-06~10 与 batch-16~19 代理已回源码逐字核实（文中"已核实"者逐一打开确认）；其余批次为代理抽查核实，行锚可信、定性需在修复轮复核。
- 合计：约 284 条原始发现（FIX-NOW 43 / CODE 94 / DECISION 41 / OBS 106，批次间少量重复已由各代理去重）。
- 分诊结果与处置：见 `docs/G1_BACKLOG_20261214.md`。以下为五批次原始报告存档（未改写）。

---

## 批次 01-05（Python 主代码 src/bookfriend，107 页）

### batch-01（6 页）
- [CODE] harness/subagent/runtime.py → _settle/_notify/recover 三处 except pass 吞异常，持久化失败无告警（L974-L994、L1017-L1025、L1448）｜失败路径补日志与计数
- [OBS] harness/subagent/runtime.py → _descriptor_of 白名单严格校验，加字段旧会话报 NOT_RESUMABLE（L1162-L1168）｜评估版本兼容策略
- [CODE] app/runtime.py → end_replace finally 中重复 discard，靠集合幂等掩盖（L420-L421 与 L435-L437）｜删冗余释放
- [DECISION] app/runtime.py → _research 固定 wait(90) 超时即 dispose，长任务无处续跑（L1478）｜决策长任务续跑语义
- [CODE] app/legacy.py → _read_records 坏行静默跳过，导入丢记录无计数（L79-L80）｜坏行计数并告警
- [OBS] app/legacy.py → export_session 继承失真 answeredCount 基线进 meta（L1314-L1337）｜评估导出时重算
- [OBS] app/legacy.py → header_for 把 cwd 固定 record.root，丢旧会话原始目录（L150）｜确认是否保留原值
- [CODE] harness/agent/loop.py → 预算超限以 USER 取消，日志无法区分预算超时与用户取消（L855-L871）｜引入专属 CancelReason
- [OBS] harness/agent/loop.py → _admit_system 仅比最近一条系统记录，重复内容可再写盘（L825-L834）｜全历史去重比对
- [FIX-NOW] server.py → CORS 硬编码 localhost:5173 两源，开发端口变更即失效（L136-L145）｜改为环境变量配置
- [OBS] server.py → 健康检查重新 get_model 取 provider，与 harness 注册状态可能不一致（L406-L407）｜复用 harness 内 provider
- [CODE] librarian.py → _parse_json 取首{到尾}区间，多对象输出误取或失败（L187-L191）｜JSONDecoder 逐段解析
- [CODE] librarian.py → 缺语料指纹的 Journal 告警后继续，可能引用失效坐标（L809-L819）｜拒绝处理或强制重扫
- [FIX-NOW] librarian.py → 导入区 L21-L23 空行与分组冗余，纯风格问题｜整理 import 排序

### batch-02（10 页）
- [CODE] knowledge.py → active 指针损坏/非 active 静默回退无告警（L594-L610）｜损坏时记日志并显式修复
- [OBS] knowledge.py → 折叠 O(行数) 全量扫描无索引，长日志每次读取全解析｜增量折叠或内存索引
- [CODE] harness/llm/types.py → ToolCallBlock.name 允许空串（L146），派发以空名查注册表｜构造期强制非空
- [CODE] harness/session/events.py → validate_event_data 对未知事件类型静默放行（L381-L382）｜未知类型告警或拒绝
- [CODE] domains/novel/pack.py → int(args.get()) 直转，非数值抛 ValueError 而非输入校验错误（L89-L91、L139-L142、L160-L162）｜统一校验转 INVALID_ARGS
- [CODE] domains/novel/pack.py → 检索前递增 web_calls，失败也计用量（L341）｜成功后再计数
- [OBS] domains/novel/pack.py → book_map 有结果时 note 固定覆盖统一提示，原 note 丢弃（L226-L235）｜保留或合并原 note
- [CODE] harness/tools/pipeline.py → 超时协作式，future.result() 二次等待无超时可长阻塞（L730-L733）｜加兜底超时
- [CODE] harness/tools/pipeline.py → 超时/成功竞态下 _finish 双调，post_execute 重复触发（L477-L482；_finish L645 无守卫，已核实）｜加一次性守卫
- [CODE] book_map.py → LIKE 查询未转义 %/_，查询词含通配符放宽匹配（L362-L368）｜ESCAPE 子句转义
- [CODE] book_map.py → complete_chapters 批次异常被吞，summary_batches 归 0 且失败不阻断（L680-L691）｜显式失败状态上报
- [DECISION] prior_selection.py → holdout 通过数持平不拒绝晋升（L487-L489，已核实）｜决策 tie 是否晋升
- [CODE] harness/llm/adapters/openai_responses.py → extra_body 末尾 update 可覆盖 model 等关键键（L229-L230）｜关键键白名单保护
- [OBS] harness/llm/adapters/openai_responses.py → 空块+Stop 判 EMPTY_RESPONSE，仅 reasoning 回复易误判（L505-L509）｜按可见块判定
- [CODE] profile.py → overlay 以分号拆分，正文含分号被误拆；≥4 字包含匹配易误判（L163、L187）｜改结构化字段存储
- [OBS] profile.py → build_profile 捕获全部异常静默降级启发式（L531-L533）｜降级结果显式打标

### batch-03（17 页）
- [CODE] knowledge_db.py → FTS 异常静默回退 LIKE，排序结果不一致且不易察觉（L409-L410）｜回退路径记日志
- [OBS] knowledge_db.py → search_wiki FTS 仅服务无空格查询，trigram 索引利用率低｜空格查询也走 FTS
- [CODE] harness/llm/adapters/openai_chat.py → 工具块按 2+index 归并不按 id，同 index 异调用被合并（L372-L373，已核实）｜按 call id 归并
- [CODE] harness/llm/adapters/openai_chat.py → _payload assistant 只发 text 拼接，多模态块静默丢弃（L172）｜显式拒绝或序列化
- [FIX-NOW] ingest.py → _heading(line) 在 split_chapters 循环被调两次，大文本重复正则（L71-L73）｜提为局部变量
- [CODE] ingest.py → replace_book_text 用 rename 序列非原子，两次 rename 间崩溃留半替换状态（L356-L357）｜原子目录交换或崩溃恢复
- [OBS] ingest.py → 回滚多处 except OSError: pass，备份留存仅靠命名约定无日志（L389 起）｜清理失败记日志
- [CODE] harness/session/jsonl.py → create 后继构造失败时 unlink 已成功落盘的会话（L239-L241，已核实）｜先构造成功再换入路径
- [OBS] harness/session/jsonl.py → _read_file errors="replace"，编码损坏伪装成合法内容（L348）｜替换处记 warning
- [CODE] harness/llm/stream.py → has_visible_content 对 ToolCallChunks 与含 name 的 RawChunk tool 口径相反（L374-L377 与 L405-L406）｜统一判定口径
- [FIX-NOW] harness/llm/compat.py → ChatClient.protocol 类属性声明被 __init__ 覆盖，声明失真（L405）｜删除误导性属性
- [CODE] harness/llm/compat.py → chat 显式 del tool_choice，强制工具选择静默失效（L331，已核实）｜透传或显式报错
- [OBS] harness/llm/compat.py → circuit_snapshot 恒空 dict，四个 fallback 计数器从不递增（L63-L66）｜接计数或删除
- [CODE] harness/subagent/control.py → list_agents 直读 runtime._lock/_agents 私有成员（L268-L269）｜runtime 提供公开快照接口
- [CODE] harness/compaction/region.py → _close_once 失败静默吞，遗留 compaction/start 后续压缩一直 busy（L190、L384）｜失败落显式 end 或告警
- [OBS] harness/llm/adapters/messages_translate.py → merge_messages_usage 缓存计数可能与 output 重复累加（L50）｜核实各 provider 口径
- [CODE] journal.py → _read_unlocked 静默跳过损坏行，外部半写丢整行无报警（L205）｜坏行计数并告警
- [CODE] harness/session/session.py → close 失败仍置 _closed=True，flush 失败后无法重试（L373-L381，已核实）｜失败保留可重试态
- [CODE] harness/jobs/controls.py → job_output 读取即消费 pending 通知，调用方失败即丢失（L184-L187）｜失败时回填或重投
- [OBS] evidence.py → citations_from_spans 按行去重，同一行二次引用只留首条（L357）｜改区间级去重
- [OBS]（跨页共性）监听器/回调异常多处静默吞：session._notify（L324-L327）、agent/inbox（L262-L265）、llm/cancel、api/fastapi sender｜统一错误日志钩子

### batch-04（28 页）
- [FIX-NOW] harness/context/system_prompt.py → render_prompt 的 retire 过滤条件在现数据结构下永不生效，冗余分支（L291 起）｜删除或修正条件
- [CODE] harness/llm/adapters/messages_serialize.py → _tool_input 非法 JSON 静默降级空输入 {}，工具无参执行（L175-L180，已核实）｜抛错交上层归一
- [FIX-NOW] domains/smoke/pack.py → 模块注释称语料"不在代码库中"，实际硬编码本文件（L1，已核实）｜改注释
- [CODE] harness/llm/transport.py → _set_read_timeout 依赖 urllib 内部属性链 fp.raw._sock，版本变化静默失效（L213）｜加降级日志
- [CODE] library.py → get 缺指纹时读路径回写 book.json，读带副作用且 list() 逐本触发（L184-L196，已核实）｜迁到显式修复入口
- [DECISION] library.py → delete 直接 shutil.rmtree 无二次确认（L210 起）｜决策是否加确认/软删
- [CODE] reader.py → load_reader 损坏文件静默重建，原档案内容不可恢复（L133-L141）｜重建前备份损坏文件
- [CODE] reader.py → 删除用 ≥4 字双向包含匹配，可能误删相近条目（L23-L26）｜改精确/token 匹配
- [CODE] internal_auth.py → secret 为空时静默跳过全部鉴权，fail-open（L131-L133，已核实）｜空 secret 拒绝启动
- [CODE] internal_auth.py → nonce 防重放仅进程内（L19、L71-L76），多实例可重放、重启丢失｜共享存储或文档化单实例
- [OBS] harness/llm/adapters/anthropic_messages.py → _endpoint 依赖 /v1 与 /messages 后缀启发式，异常 base_url 拼错（L235）｜规范化 URL 处理
- [FIX-NOW] harness/api/subagent.py → _lineage 的 child_id 参数声明未用（L118）｜删除死参数
- [OBS] harness/compaction/engine.py → 摘要重试包装器在 _compact 与 compact_now 重复实现（L133-L143 与 L239-L249）｜抽公共函数
- [OBS] harness/llm/retry.py → always 模式 max_retries=None 无上限（L207），依赖上层干预｜加绝对上限
- [DECISION] harness/api/fastapi.py → 主体解析默认恒为 "owner"，无 principal_resolver 时等同单用户边界｜部署策略决策
- [OBS] harness/context.py → calibration 实例态未持久化，重启回 1.0｜可选持久化校准

### batch-05（46 页）
- [FIX-NOW] harness/llm/cancel.py → deadline._timer 动态属性未在 __init__ 声明，仅 type: ignore（L124）｜__init__ 声明为 None
- [CODE] harness/tools/batch.py → assert 承载控制流，-O 运行时被移除，异常槽位变 KeyError（L158、L167，已核实）｜改显式类型检查
- [CODE] harness/knowledge/jobs.py → _prune 中 remove 抛 ValueError 即 continue，任务不删也不出队，反复计入超限（L154-L160，已核实）｜该分支同样出队
- [CODE] architecture.py → _node 两分支返回值相同，LAYERED 判定死代码（L41-L44，已核实）｜确认意图后删除或补逻辑
- [CODE] prompts.py → build_research_prompt 用 replace 插值，正文含 {title} 字样同样被替换（L127）｜改 format 或唯一占位符
- [CODE] harness/context/runtime.py → 段落名未转义直接进 <{name}> 标签，非法字符破坏结构（L33，escape 仅处理 </system-reminder>）｜name 合法化校验
- [CODE] harness/subagent/projection.py → 缺失字段 str(None) 生成 "None" 写入视图（L30-L33）｜缺失改空串或省略
- [CODE] harness/subagent/projection.py → subagent/end 的 runId 不匹配静默 return，状态停留 running（L90-L91）｜失配记日志/标记
- [CODE] app/routes.py → CorruptSessionError 返回 500 且 detail=str(error)，可能泄露内部路径（L44、L67）｜脱敏 detail
- [CODE] harness/agent/messages.py → 块转换 str() 兜底，None 变 "None" 进入上下文文本（L27-L34）｜None 跳过或空串
- [OBS] memory.py → 空查询返回全部前 limit 条，导航卡易被误当检索结果（L32-L40）｜空查询直接拒绝
- [OBS] harness/compaction/summarizer.py → assistant 降级为 UserMessage、非文本块全丢，注释未声明动机（L64、L73）｜文档化取舍
- [OBS] harness/jobs/ring.py → list.pop(0) O(n) 头删，长输出裁剪成本线性（L69）｜改 deque
- [OBS] harness/tools/registry.py → get/get_all 每次完整展平并全量去重，高频调用 O(n)（L58、L64）｜缓存展平结果
- [OBS] harness/llm/config.py → _positive 对非数值与负值都抛 TypeError，无法按类型区分（L12）｜非数值改 ValueError
- [OBS] domains/web.py → 同步阻塞请求无重试退避，仅依赖 provider.timeout｜加超时重试策略

### batch-01~05 汇总
- FIX-NOW（8）：server.py CORS 硬编码、librarian 导入风格、ingest._heading 双调用、compat.ChatClient.protocol 失真声明、smoke/pack L1 注释失实、system_prompt.render_prompt 死分支、api/subagent._lineage 死参数、cancel._timer 未声明
- CODE（33）：最重者为 fail-open 鉴权（internal_auth 空 secret）、静默数据丢失簇（legacy._read_records、journal、jsonl.create unlink、reader.load_reader、library.get 写副作用）、语义正确性簇（openai_chat 按 index 合并工具调用、stream 口径相反、messages_serialize 空输入降级、projection "None"/running 停留、batch.py -O 崩溃、knowledge/jobs._prune 卡死、pipeline._finish 双调、routes 500 泄露路径、architecture 死分支、context/runtime 标签未转义、prompts.replace 碰撞）
- DECISION（4）：app/runtime._research 90 秒硬超时、prior_selection holdout tie 晋升、library.delete 无确认 rmtree、fastapi 默认单用户 "owner"
- OBS（26）：多为性能（knowledge O(n) 折叠、registry 展平、ring.pop(0)）、口径一致性（TTFT/usage 统计、citations 去重）、以及跨页共性"监听器/回调异常静默吞"，建议以统一日志钩子一次性收编

---

## 批次 06-10（Python 小文件与 tests/，142 页）

### CODE（产品代码缺陷，已回源码验证）
- [CODE] src/bookfriend/harness/jobs/pump.py → L40 poll_ms≤0 未校验，wait(0) 退化为忙循环空转｜构造时 clamp 最小轮询间隔
- [CODE] src/bookfriend/harness/jobs/pump.py → L62-63 源读失败一次即永久跳过，后续输出静默丢弃不重试｜失败后限次重试或显式终止上报
- [CODE] src/bookfriend/harness/jobs/projection.py → L67-68 job/settled 早于 registered 到达被静默吞掉，目录不补录｜未知 jobId 的 settled 落占位行
- [CODE] src/bookfriend/app/settings.py → L37 int(env) 无捕获，BOOKFRIEND_BOOK_CACHE_SIZE 非数字即启动崩溃｜异常回退默认值并告警
- [CODE] src/bookfriend/harness/subagent/errors.py → L28-31 默认 code="SUBAGENT_ERROR" 不在 _ERROR_CODES，缺省构造必抛 ValueError｜改合法默认码或删默认
- [CODE] src/bookfriend/harness/meter/estimate.py → L19 dict arguments 经 str() 成 Python repr，token 估算随表示漂移｜改按 JSON 序列化长度
- [CODE] src/bookfriend/harness/meter/estimate.py → L26-27 非 list 的 content 一律记 4 token，长字符串内容被低估（影响预算判定）｜字符串按长度计入
- [CODE] src/bookfriend/harness/meter/estimate.py → L44-45 不可 JSON 序列化的工具对象抛 TypeError 无兜底｜json.dumps(default=str)
- [CODE] src/bookfriend/state.py → L29 last_tools 直接引用传入列表未复制，外部后续改动污染状态字典｜改 list(last_tools)
- [CODE] src/bookfriend/usage.py → L18-25 TokenMeter.add 无锁，多线程并发累加丢更新｜加锁或注明单线程契约
- [CODE] src/bookfriend/harness/projection/registry.py → L41-52 任一投影 apply 抛异常炸掉整个 snapshot，投影间无隔离｜按投影隔离或显式快速失败
- [CODE] src/bookfriend/atomic.py → L10 与 knowledge.py L92 重复实现 write_json_atomic，两处分叉致写入格式不一致｜收敛单一实现
- [CODE] src/bookfriend/logging_setup.py → L15 默认日志路径 parents[2]/logs，包安装后落 site-packages 不可写｜改用户级路径推导
- [CODE] src/bookfriend/harness/agent/tool_step.py → L45 declares 按对象身份比较，上游重建等价定义即判 False｜改值比较或文档化契约
- [CODE] src/bookfriend/harness/knowledge/policy.py → L9-18 黑名单按字面工具名过滤，改名即静默放行｜工具改名回归测试或注册表校验

### DECISION
- [DECISION] src/bookfriend/app/settings.py → L31-35 internal_auth_secret 缺省空串，空=禁鉴权还是拒启动未定义｜拍板安全姿态并显式化
- [DECISION] src/bookfriend/harness/knowledge/policy.py → L9-12 无人值守运行用黑名单语义，新危险工具默认放行｜决策是否切白名单
- [DECISION] src/bookfriend/app/settings.py → L43 max_upload_bytes 硬编码 80MB 无环境变量入口｜决定是否开放配置（小改+决策）

### FIX-NOW（低风险可直接改）
- [FIX-NOW] tests/test_api_contract.py L21、tests/test_harness_v1_08b_registry.py L43 → 契约 JSON 相对路径打开，CWD 非仓库根即失败｜改 Path(__file__) 锚定（测试自身缺陷）
- [FIX-NOW] tests/test_context_budget.py → L95 _result 助手全文件未引用，死代码｜删除
- [FIX-NOW] src/bookfriend/logging_setup.py → L81 非法级别名静默回退 INFO，拼写错误难发现｜回退时打 warning（一行直改）

### OBS
- [OBS] tests/test_harness_v1_03_pipeline.py L221 等 → 多文件 sleep/wait 固定秒级超时，慢机误报（同见 v1_04_agent、v1_08a_runtime、v1_09a_registry、v1_11a_recovery）｜统一 wait_until 并放宽
- [OBS] tests/test_app_v1_10b_runtime.py 等 → 大量断言私有成员（_runtimes/_store/waiters/runner._build/_settling），重构即成片失败｜收敛公开 API 或集中白盒夹具
- [OBS] tests/test_librarian.py、test_harness_v1_08a_runtime.py、test_harness_v1_09a_tools.py 等 → 断言绑定中英文文案、em dash 与错误码字符串，改文案即碎｜改断言结构化字段
- [OBS] tests/v1_09_helpers.py → buffer_source.read 按字节偏移切片直接 decode，偏移落在多字节字符中间抛 UnicodeDecodeError｜decode 前 UTF-8 边界对齐
- [OBS] tests/v1_04_helpers.py → scheduled 线程异常被吞仅返回布尔，失败原因不可见｜捕获保存并在断言处重抛
- [OBS] tests/test_contract_c0_vectors.py、tests/test_internal_auth_ws.py → 时间戳过期/nonce 重放拒绝分支两处均未覆盖（安全覆盖盲区）｜补拒绝向量用例
- [OBS] tests/test_usage_cache.py → cache_miss 由 prompt−cached 推导，与逐次累加口径在部分缓存场景会分歧｜锁定口径并断言一致
- [OBS] tests/test_no_legacy.py → 非 UTF-8 文件直接报错而非跳过；注释出现禁词同样触发失败｜跳过二进制文件
- [OBS] tests/test_harness_v1_02b_live.py → 断言 ReasoningBlock 必存在，供应商不支持 effort 时即失败（默认跳过）｜按协议能力条件断言
- [OBS] src/bookfriend/harness/jobs/projection.py → L15-18 缺失 jobId/kind 变 "None" 字符串、startedAt 补 0 无法区分未提供｜哨兵化缺失值
- [OBS] src/bookfriend/logging_setup.py → L72 幂等判定仅看已挂 handler，外部先挂 handler 即整体跳过装配｜判定排除非本模块 handler
- [OBS] src/bookfriend/__init__.py → L3 版本号与 pyproject 双维护（当前一致 0.2.0），漂移无防护｜以 pyproject 为单一来源

覆盖说明：batch-06（36 页）13 个产品 CODE + 3 DECISION + 3 OBS；batch-07~10（106 页测试/夹具）测试自身缺陷多为模式化易碎性；2 个 FIX-NOW 级测试缺陷；未发现测试页暴露的未记录产品缺陷。已核对 .env.example 覆盖代码中全部 BOOKFRIEND_* 键；__init__.py 与 pyproject 版本当前一致。

---

## 批次 11-14（scripts/ 与 web-next/，98 页）

### FIX-NOW
- [FIX-NOW] scripts/audit_evidence.py → L224 默认 DSH 路径硬编码 Windows 本机路径，他机直接退出 2｜改为参数/env 注入
- [FIX-NOW] scripts/v1_11a_ui_gate.py → L69 page 含字面占位符 `<book>` 未替换真实书 id｜生成证据时替换
- [FIX-NOW] scripts/patch_evidence_ranges.py → L111-L114 存在 unresolved 仍退出 0，调用方无感知｜unresolved 退出非 0
- [FIX-NOW] scripts/v1_10b_evidence_scan.py → utf-8 严格解码，非 UTF-8 文件抛 UnicodeDecodeError 且不写产物｜捕获记 failed
- [FIX-NOW] scripts/evidence_provenance.py → git 调用 text=True 未指定 encoding，非 ASCII 路径平台相关｜显式 utf-8
- [FIX-NOW] web-next/.gitignore → 未忽略 .env*/*.local，本地密钥文件有误提交风险｜补忽略规则（本轮已处置）
- [FIX-NOW] web-next/package.json → 无 engines 字段，Node 版本不受 Vite6/ESLint10 隐含要求约束｜补 engines
- [FIX-NOW] web-next/eslint.config.js → e2e/perf-first-frame.mjs 不在 lint files 范围，perf 脚本不受约束｜补 .mjs 匹配
- [FIX-NOW] web-next/vite.config.ts → 后端地址硬编码无 env 入口，换端口需改源码｜改为环境变量
- [FIX-NOW] web-next/.prettierrc → 未引入 eslint-config-prettier，格式与 lint 规则潜在冲突｜安装并对齐
- [FIX-NOW] web-next/index.html → 无 CSP、无 referrer 策略 meta｜补安全响应头/meta

### CODE
- [CODE] web-next/src/harness/transport.ts → fetchPage 直接 response.json() 未检查 HTTP 状态，错误页被当无效帧｜先查 response.ok
- [CODE] web-next/src/harness/contract.ts → decodeServerFrame 对 error 帧强制整数 generation，缺字段即协议错误，与 streamId 可缺省不一致｜放宽为可选
- [CODE] web-next/src/harness/store.ts → reconcilePending 在 messages 非数组时静默跳过，回声 pending 永久残留｜补校验并清理
- [CODE] web-next/src/features/harness/HarnessChatPage.tsx → Enter 未排除输入法组合态（与 Composer L49-L58 不一致），中文误发送｜补 isComposing 判断
- [CODE] web-next/src/features/chat/MessageRow.tsx → 「（已停止」中文文案参与逻辑判断（L76），改文案即变行为｜改用 status 集合判定
- [CODE] web-next/src/features/citations/CitationDrawer.tsx → effect 依赖 citation 对象引用致重复请求；cancelled 仅软取消请求仍飞行｜依赖改 id+AbortController
- [CODE] web-next/src/api.ts → 全部请求无 AbortSignal/超时，错误一律折叠 Error(detail)，无 401 处理｜统一支持 signal
- [CODE] web-next/src/harness/runtime.ts → submit 吞异常，调用方只能靠 pending 间接判断失败｜上抛或返回结果
- [CODE] web-next/src/features/library/LibraryPage.tsx → onDrop 只取 files[0] 静默丢弃其余，且无前置体积限制｜提示并校验
- [CODE] web-next/src/App.tsx → 404 用原生 `<a href="/">` 整页刷新；懒加载 chunk 失败仅落全局错误页无重试｜改 Link+路由级 ErrorBoundary
- [CODE] web-next/src/harness/useSessionRuntime.ts → sessionId 空串仍构造 `.../sessions//messages` 路径｜前置校验早退
- [CODE] web-next/src/features/models/ModelPicker.tsx → modelsQuery.error 未被读取，失败不展示且无重试入口｜渲染错误+重试
- [CODE] web-next/src/features/models/modelsApi.ts → 无并发保护，快速连续切换后到响应覆盖先到｜请求序守卫
- [CODE] web-next/src/features/sessions/SessionSidebar.tsx → 过滤把无答复且非当前会话整体隐藏，其删除入口不可达｜过滤不影响删除路径
- [CODE] web-next/src/harness/views.ts → 服务端未回传消息 id 时同一发送显示 pending+durable 双条｜按 turn+内容对齐
- [CODE] web-next/src/ui/Modal.tsx → 未传 description 时无 aria-describedby 兜底，无障碍描述缺失｜补 VisuallyHidden
- [CODE] scripts/v1_10b_export_legacy.py → L31-L32 stat 声明可 None 仍直接访问 .stat.header，解析失败 AttributeError｜判空后退出码 2
- [CODE] scripts/v1_10b_concurrency.py → L421 相对路径 read_text 未基于 ROOT，非仓库根启动即 FileNotFoundError｜基于 ROOT
- [CODE] scripts/v1_05_smoke.py+scripts/v1_06_smoke.py → 相对路径写文件不建目录，cwd 敏感即抛错不写产物｜基于 ROOT 并 mkdir
- [CODE] scripts/patch_evidence_ranges.py → 原地改写无备份，子串匹配可能命中错行把区间放宽到无意义范围｜行级锚点+备份

### DECISION
- [DECISION] web-next/src/features/chat/RichText.tsx → 仅支持 `**bold**` 与 `>` 引用，其余 Markdown 原样显示｜是否扩展渲染需决策
- [DECISION] web-next/src/styles/tokens.css → 仅浅色令牌无 dark 覆盖；--muted 与 --faint 明度接近语义不可辨｜是否支持深色需决策
- [DECISION] web-next/src/features/harness/HarnessChatPage.tsx → 纯文本渲染+renderWindow 200 条硬编码，早期内容不可回看｜会话历史策略需决策
- [DECISION] web-next/src/features/chat/MessageRow.tsx → 引用截断 3 条无更多入口，非 quoted 类型被丢弃且无说明｜引用展示策略需决策
- [DECISION] web-next/src/features/harness/SubagentPanel.tsx → 每个选中子代理各建一条连接不复用，多开即并行流｜连接复用策略需决策
- [DECISION] scripts/v1_11a_perf.py → 在真实服务创建/删除会话写线上目录（L186-L317）｜perf 是否隔离环境需决策
- [DECISION] scripts/v1_10b_browser.py → status:"open" 也算执行成功仅退出码 1 表达；不设 RUN_LIVE_LLM 整体跳过｜门禁口径需决策
- [DECISION] web-next/src/lib/format.ts → groupLabel「昨天」按零点减 24h 非日历日，时区边界偏差｜时间口径需决策

### OBS
- [OBS] scripts/v1_09b_demo.py+v1_08a_demo.py+v1_08b_demo.py → mkdtemp 临时区无 rmtree 累积（L598/L197/L516）｜补 finally 清理
- [OBS] scripts/v1_08a_demo.py+v1_10a_demo.py → DSH_COMMIT 硬编码常量（L59/L55）不校验对应版本｜从依赖读取
- [OBS] scripts/v1_04_smoke.py → ScriptedAdapter.stream 用 pop(0)，超三条脚本抛 IndexError 无可读结论｜显式报错
- [OBS] scripts/v1_10b_parity.py → archives[-1] 按 sessions-cleanup-* 字典序选目录，多批次会选错｜按时间戳选
- [OBS] scripts/v1_10b_rollback.py → 路由扫描仅覆盖 src/bookfriend/server.py（L57-L58），迁移即盲区｜扩大扫描
- [OBS] scripts/architecture_audit.py → 结果只打印不落盘无 provenance，不可追溯复用｜落盘为证据
- [OBS] scripts/v1_10b_mutations.py → killed=code!=0 不区分探针断言杀死与变异语法错误｜分类记录
- [OBS] web-next/e2e/harness.ts → MuxMock 从不发 end/error 帧不触发修复页，丢帧终态路径 e2e 无法覆盖｜补 mock 能力
- [OBS] web-next/e2e/visual.spec.ts → 快照无 maxDiffPixels/threshold，跨机字体渲染易像素失败｜设阈值
- [OBS] web-next/e2e/perf-first-frame.mjs → 单次采样无中位数，domcontentloaded 语义非首帧；仓库无调用方接入｜多次采样并接门禁
- [OBS] web-next/src/styles/harness.css → chip/banner 文字色硬编码（#e2efe2 等），深色主题对比度不受控｜改用 token
- [OBS] web-next/src/styles/citations.css → `.modal` 无 max-height 与滚动，长内容溢出视口｜加高度限制
- [OBS] web-next/src/ui/ErrorBoundary.tsx → 直接展示 error.message 可能泄露内部信息，且无应用内恢复入口｜脱敏+重置入口
- [OBS] web-next/src/features/chat/TurnProgress.tsx → Date.now() 差值计时不抗时钟跳变；writing 优先隐藏 running 工具步骤｜用单调时钟
- [OBS] web-next/src/features/chat/progress.ts → read_chapter end<start 仍输出区间未校验；新工具回退展示英文名｜补校验
- [OBS] web-next/src/lib/format.test.ts → 仅覆盖 formatElapsed，formatCount/formatDate/formatRelative/groupLabel 零断言｜补测
- [OBS] web-next/src/harness/sessionsApi.ts → 与 api.ts/modelsApi.ts 三处 readJson 重复实现且错误文案不一致｜合并复用
- [OBS] web-next/src/harness/transport.ts → queue 无上限，长时间 repairing 持续堆积；debug 方法编译进产物可外部调用｜加上限并裁剪
- [OBS] web-next/src/types.ts → 全部编译期约束无运行时校验，后端字段改名静默 undefined｜评估运行时校验层
- [OBS] web-next/src/styles/base.css → .sr-only 用旧 clip 语法未配 clip-path 回退｜补回退
- [OBS] web-next/e2e/reader.spec.ts → 断言 CSS 具体数值 780/560/0.001s，样式重构即失败｜改语义断言

---

## 批次 16-19（platform/ Java 主代码与测试，139 页，去重后 60 条）

路径缩写：gw=app-gateway，core=app-core，其余为模块目录名；/test/=测试代码。

### FIX-NOW
1. [FIX-NOW] docs/wiki/pages/*Mapper.java.md（16/17 批多页）→「幂等/唯一性未见 DDL 证据」表述与 V1-V8 迁移冲突（唯一键均已存在）｜修订 wiki 页表述（本轮已处置 OrderMapper/QuotaMapper 两页）
2. [FIX-NOW] contract/test/contract/ModuleBoundaryTest.java L26/L38/L49/L60 → `allowEmptyShould(true)` 使包名拼错或模块缺失时规则空转通过｜改 false 并跑 CI 验证无违例
3. [FIX-NOW] catalog/catalog/service/CatalogExceptions.java → 80MB 上限硬编码进异常文案常量，阈值变更即文案失真｜文案改为引用共享常量拼接

### CODE
4. [CODE] gw/gateway/GatewayErrors.java L36 → wrap 用 `"code"` 子串判断透传，上游正文含该字样即绕过统一错误体（已核实）｜改 JSON 结构解析后再透传
5. [CODE] gw/gateway/InternalHmacFilter.java L37 → nonce 去重为进程内 ConcurrentHashMap，多实例部署可跨实例重放｜改共享存储去重或声明单实例部署
6. [CODE] gw/gateway/GatewayUpstream.java L20-23 → URI.create 字符串拼接无规范化，pathAndQuery 携 `../`/绝对 URL 可改写目标｜转发前规范化+白名单校验
7. [CODE] gw/gateway/MuxHandshakeInterceptor.java L28-32 → query 未做 URL 解码，`%`编码 ticket 原样 consume 必兑换失败｜decode 后再 consume
8. [CODE] core/config/MustChangePasswordFilter.java L26 → 用 getRequestURI 精确匹配且不剥 context-path，非根部署时改密接口被自身 403｜剥离 context-path 或用 AntMatcher
9. [CODE] common/ApiError.java L6-9 → `of` 把 code.name() 同时填进 message，对外文案为机器码（已核实）｜补 ErrorCode→人类可读文案映射，注意前端兼容
10. [CODE] catalog/catalog/persistence/BookMapper.java L15-31 → COLUMNS 读 fingerprint 但 insert 不写该列，插入路径恒为 NULL（已核实）｜补写入或删列
11. [CODE] order/order/service/OrderService.java L77-79 → 明细记商品原价 product.priceCents()，秒杀单与实付金额不一致（已核实）｜改传实付单价并回归对账
12. [CODE] quota/quota/persistence/PricingMapper.java L14-25 → findDefault 无 `effective_from<=now` 条件，未来生效规则会被选中计价（已核实）｜加时间条件
13. [CODE] wallet/wallet/persistence/AccountMapper.java L30-36 → addAvailable 无下限保护，误传负数可把余额扣成负值｜SQL 加 `available+x>=0` 条件
14. [CODE] wallet/wallet/service/WalletService.java L220-222 → settleReservation lot 与余额不一致时整单回滚，结算反复失败无出口｜加对账告警与拆分处理
15. [CODE] wallet PayLedger/TokenLedgerMapper → 先 COUNT 再 INSERT 幂等竞态，唯一键可兜底但撞键异常未转幂等返回｜捕获重复键返回既有记录
16. [CODE] fs/fs/persistence/UserQuotaMapper.java → insertInitial 并发首次请求撞唯一键直接抛库异常，未转「已达上限」｜捕获重复键转业务异常
17. [CODE] catalog/catalog/service/CatalogService.java L38-46 → 去重命中但 books.findByUploadId 为空时重建 Book，可出现一 upload 多 Book｜命中分支补不变式检查
18. [CODE] catalog/catalog/service/CatalogService.java L34-46 → 文件已落盘但 DB 插入失败留孤儿文件，无补偿逻辑｜失败清理+启动对账清扫
19. [CODE] core/internal/PythonImportClient.java L43-45 → JSON 手工拼接仅转义反斜杠/引号，控制字符未处理｜改标准序列化器
20. [CODE] core/core/auth/AuthController.java L94-95 → ipHash 取 getRemoteAddr，反向代理后是代理地址，摘要失真（已核实）｜按部署支持 X-Forwarded-For
21. [CODE] acct RefreshTokenService+RefreshTokenMapper → 无过期/已吊销行清理任务，表随轮换无界增长｜加清理 job
22. [CODE] fs/fs/service/FlashSaleStatusJob.java → activateDue 与 endDue 共用同一 try，前者异常跳过本轮后者｜拆分 try 块
23. [CODE] recon/ReconService.java L52-54 + order OrderTimeoutJob + fs FlashSaleStatusJob → 任务失败或吞掉仅 warn 或裸抛调度器，无告警升级｜统一 job 错误处理与失败指标
24. [CODE] pay/pay/service/RefundService.java → windowHours<=0 时所有退款被拒且无启动期参数校验｜配置校验 fail-fast
25. [CODE] gw/test/GatewayProxyIT.java L172-179 → @BeforeEach 未重置 WS_HANDSHAKE_HEADERS/BANNED_HITS，静态态跨用例残留｜补复位
26. [CODE] core/test/InternalContractIT.java → 未断言传他人 user_id 时不被越权扣费（负控制缺口）｜补跨用户 user_id 拒绝用例

### DECISION
27. [DECISION] pay/pay/service/FulfillmentService.java L69-80 → 非 PAID 的 order.paid 事件静默标记 PUBLISHED，不发放不报错（已核实）｜确认异常时序是否需告警/重投
28. [DECISION] pay/pay/service/RefundService.java L67+L116-118 → 仅全额退款；lot 已消费退款整笔回滚失败｜部分退款与已消费批次退款策略
29. [DECISION] acct/account/service/AccountService.java L63-65 → 登录无失败计数/锁定，暴力破解防护不在该层｜是否引入防爆破策略
30. [DECISION] acct/account/service/AccountService.java L110-114 → 密码强度仅要求字母+数字｜是否提升强度策略
31. [DECISION] common/security/DevSecrets.java → 纯黑名单判定，弱值（如 prod-secret-123）判为合法，无长度/熵校验｜是否加强度要求
32. [DECISION] core/config/SecurityConfig.java L76-77 → Swagger/api-docs 全 profile 放行，生产暴露面取决于部署层｜prod 是否屏蔽
33. [DECISION] gw/gateway/WsTicketService.java L19 → ticket 存单实例内存，多副本网关需会话粘滞或共享存储｜部署架构决策
34. [DECISION] quo/quota/service/QuotaService.java L125-126 → 超预留差额记 unbilled_credits 不扣款，存在收入缺口｜业务是否接受
35. [DECISION] quo/quota/service/QuotaService.java L195-197 → 定价为全局单条默认规则，无 jobType/模型差异化｜多模型定价策略
36. [DECISION] common/audit/AuditService.java → 审计插入失败沿业务链抛回可回滚整笔业务操作｜审计是否允许失败不阻断业务
37. [DECISION] contract/test/PythonLiveContractTest.java → 环境变量缺失静默跳过，CI 无覆盖且不变红｜CI 是否强制要求
38. [DECISION] core/bootstrap/AdminBootstrap.java → 管理员密码明文配置注入；已存在管理员时改配置静默失效不报错｜引导与改密策略

### OBS
39. [OBS] gw/gateway/GatewayProxyController.java L268-281 → 请求体整体读内存，85MB 上限并发下有内存压力｜容量评估/限流
40. [OBS] gw/gateway/GatewayWebSocketConfig.java → maxSessionIdleTimeout=0 无回收策略，连接可长期累积｜补心跳/回收
41. [OBS] gw/gateway/InternalHmacFilter.java L92+L113 → body 整读内存翻倍；300 秒窗口时钟漂移即全 401｜NTP 同步与容量评估
42. [OBS] gw/gateway/CoreInternalClient.java L81 → 归属查询固定 5 秒同步阻塞，处于用户请求关键路径｜评估缓存/熔断
43. [OBS] core/web/ApiExceptionHandler.java L135+L195 → IAE 统一 400 可掩盖内部不一致；兜底 Exception 掩编程错误｜明确异常语义约定
44. [OBS] quo/quota/service/QuotaService.java L176-178 → expiryPoll 吞 RuntimeException，失败仅靠 RESERVED 滞留单观测（已核实，注释声明有意）｜补失败指标
45. [OBS] wal/wallet/service/WalletService.java L87-89 → postPayTxn 先插账后校验金额为正，靠事务回滚兜底（已核实）｜调整为先校验
46. [OBS] recon/ReconMapper.java L18-47 → 聚合无时间/用户过滤全表扫描；结果只写报告无告警闭环｜加分窗与告警
47. [OBS] common/outbox/OutboxMapper.java L27-48 → 拉取不加锁，多实例重复取靠各自 CAS 去重（设计如此）｜可评估 SKIP LOCKED
48. [OBS] ord/order/persistence/OrderMapper.java L70 → findItem LIMIT 1 隐含一单一明细假设｜多明细扩展时先改
49. [OBS] pay/pay/service/PaymentService.java L62-65 → 无真实支付网关，支付恒成功（演示渠道）｜接入真实渠道前补失败路径
50. [OBS] core/auth/JwtIssuer.java L28 → 用 Instant.now 无 Clock 注入，测试不可固定时间（已核实）｜注入 Clock
51. [OBS] acct RefreshTokenService L36 → noRollbackFor 是复用检测持久化的关键，误移除即失效｜加守护注释/测试
52. [OBS] core/test/QuotaFlashSaleFlowIT.java → 32 并发线程若连接池<32 退化为串行，超卖断言失去证明力｜确认池配置
53. [OBS] gw/test/WsTicketServiceTest.java → `sleep(1200)` TTL=1s 边界极窄；未覆盖并发 consume 一次性关键性质｜注入 Clock 并补并发用例
54. [OBS] core+gw test/ShutdownProbeEndpoint.java（两侧各一份）→ 同构重复实现，改动需双侧同步否则停机脚本口径不一致｜收敛为公共测试件
55. [OBS] core/test/MyBatisMySqlIT.java → 仅断言 bean 非空且 Flyway 关闭，不验证 SQL 可执行｜视为冒烟，勿当持久层回归
56. [OBS] core/test/resources/application.properties → 调度键改 1 小时依赖手动驱动；键名与 @Scheduled 占位符须逐字一致否则静默失效｜记录耦合
57. [OBS] gw/test/GatewayCorsConfigTest.java 等 → 大量断言耦合中文错误文案，文案调整即碎｜文案改动需同步测试（已记录）
58. [OBS] core/CommerceCoreApplication.java → 扫描整个 com.btxt.foundation 前缀，类路径并存时可能装配 gw 组件｜模块边界记录
59. [OBS] 7 个 *Exceptions 容器（acct/cat/fs/ord/pay/quo/wal）→ 均无错误码字段，code/HTTP 映射外置处理器，新增异常需两处同步｜演进时统一模式
60. [OBS] domain 层裸字符串 status（Activity/Allocation/Reservation/CreditLot/CreditLotStatus 等）→ 无编译期约束，拼写漂移不可检｜演进时统一枚举

修复轮优先级建议（代理建议）：先安全类（#5 nonce 多实例、#6 URI 拼接、#7 ticket 未解码、#8 改密自锁），再数据一致性类（#10 fingerprint、#11 明细原价、#12 未来定价规则、#13 负余额、#14 结算回滚循环），测试补强（#25/#26）与 job 告警（#23）随后。

---

## 批次 20-22（web/ 旧前端、platform 配置与仓库根配置，63 页）

### FIX-NOW
- [FIX-NOW] platform/.gitignore → L1-L3 未忽略 .env，真实口令会被 Git 跟踪｜增补 .env 忽略行（本轮已处置）
- [FIX-NOW] platform/.env.example → 缺生产 overlay 必填的 BTXT_GATEWAY_CORS_ALLOWED_ORIGINS｜补齐键（本轮已处置）
- [FIX-NOW] platform/.env.example → L10 对账 cron 值含空格未加引号，解析依赖 Compose 版本｜引号包裹
- [FIX-NOW] 根 .env.example → L8/L15 *_MESSAGES_BASE_URL 仅 tests 在线用例读取，src 无读取点｜注释标明非运行时键（本轮已处置：已删除）
- [FIX-NOW] 根 .env.example → L22-L26 MAX_STEPS/MAX_TOOL_CALLS 等未检索到运行时读取｜核实后加注或删除（本轮已处置：已删除）
- [FIX-NOW] 根 .env.example → 缺代码实际读取的 *_STREAM_TIMEOUT、BOOKFRIEND_INTERNAL_AUTH_SECRET 等键｜补齐样例（本轮已处置）
- [FIX-NOW] platform/scripts/compose-infra-check.sh → L9 grep -c 'healthy' 子串匹配，3 个 unhealthy 同样计数通过｜改精确字段匹配（本轮已处置）
- [FIX-NOW] platform/scripts/backup.sh → L10 mysqldump 口令走命令行参数，进程表可见｜改用 --defaults-extra-file（B3/B4 区，待用户点头）
- [FIX-NOW] platform/scripts/backup.sh → L24 rm -rf 删 7 天前目录，BTXT_BACKUP_DIR 指错即误删｜限定目录名模式再删（B4 区，待用户点头）
- [FIX-NOW] web/index.html → L6 theme-color #f5f0e6 与 styles.css --paper #f6f1e7 不一致｜统一色值（随 legacy 去留决策）
- [FIX-NOW] web/src/styles.css → L750 用 var(--paper-soft) 但 :root 未定义该变量，恒走回退值｜补变量定义（随 legacy 去留决策）
- [FIX-NOW] web/vite.config.ts → L16 代理后端硬编码 127.0.0.1:8000，无环境变量覆盖｜env 化（随 legacy 去留决策）
- [FIX-NOW] web/package.json → 无 lockfile 且无 test/lint 脚本，安装结果漂移｜提交 lockfile 并补脚本（随 legacy 去留决策）
- [FIX-NOW] platform/foundation-contract/pom.xml → L14-L53 业务模块依赖 compile 而非 test scope，误导下游｜改 test scope
- [FIX-NOW] .github/workflows/checks.yml → 无 permissions 收敛、无 concurrency，push 与 PR 对同提交重复跑｜补两个字段（本轮已处置）
- [FIX-NOW] .github/workflows/foundation.yml → 无 paths 过滤与 concurrency，文档改动也触发全套构建+双扫描｜paths 已是用户拍板的 always-run 决策，不采；concurrency 可补（修复轮）
- [FIX-NOW] .github/workflows/docs-gates.yml → L8 注释称"补齐 paths 触发"但 on 无任何 paths 过滤，注释与实现不符｜改注释或补 paths
- [FIX-NOW] CI 解释器口径 → checks 用 Python 3.13、docs-gates 用 3.12、pyproject 声明 >=3.10，低版本兼容无人验证｜统一版本口径（修复轮）

### CODE
- [CODE] web/src/api.ts → L361 SSE 仅按 \n\n 切分未归一 \r\n，后端换行风格变化整帧丢弃｜解码时归一换行（随 legacy 去留决策）
- [CODE] web/src/api.ts → L442-445 parseBlock JSON 解析失败静默返回 null，坏帧无日志｜失败时记 console 或上报（随 legacy 去留决策）
- [CODE] web/src/App.tsx → L52 轮询 effect 依赖 activeBook 整对象，每次 setState 重建 interval 计时被重置｜改依赖 id/状态（随 legacy 去留决策）
- [CODE] web/src/components/ChatView.tsx → L1115-1122 重连致命判定匹配后端中文文案，后端改文案重试语义失效｜改按错误 kind 判定（随 legacy 去留决策）
- [CODE] web/src/components/ChatView.tsx → L353-358 reader 引文提示依赖正文含"按记忆保留"，文案耦合｜改结构化标记（随 legacy 去留决策）
- [CODE] web/src/components/KnowledgePanel.tsx → L268-303 动作按钮禁用只看 busy，wiki 任务运行期间仍可点 wiki 操作｜补 wikiBusy 互斥（随 legacy 去留决策）
- [CODE] src/novel_harness/config.py → L76-L108 float()/int() 解析 env 未捕获异常，非法值直接打断启动｜包 try 给默认值
- [CODE] src/novel_harness/config.py → L10-L18 dotenv 成对剥引号，含引号密钥被静默截断｜支持转义或告警
- [CODE] src/novel_harness/config.py → L7 PROJECT_ROOT 按源码布局回溯两级，装进 site-packages 后 .env 查找失真｜加包内判定
- [CODE] src/novel_harness/book.py → 检索中 seq 为 None 的条目按 int(seq or 0) 归零，与真实 0 号章节冲突｜跳过 None
- [CODE] platform/.../db/migration/V7__quota.sql → L1-L12 计价规则无 (provider,model,effective_from) 唯一约束，重叠区间取用由 SQL 决定｜加唯一索引
- [CODE] platform/scripts/live_python_c0.sh → L25 硬编码挂载 /root/workspace/btxt-v2，他机必失败｜参数化路径
- [CODE] platform/scripts/restore.sh → L12-L13 直接覆盖 foundation 库且无先备份动作，误执行即数据丢失｜先自动备份再恢复

### DECISION
- [DECISION] platform/.../V5__payment.sql → L38 uk_pay_refunds_payment 一支付至多一条退款，部分退款需改约束｜确认退款模型后再动
- [DECISION] platform/.../V5__payment.sql → L7 channel ENUM 仅 MOCK，接真实支付渠道是产品决策｜决策后 ALTER 扩 ENUM
- [DECISION] platform/.../V8__flashsale.sql → L30-L36 fs_user_quotas 只存 used 无 limit 副本，改限额即改历史语义｜确认限额快照策略
- [DECISION] web/src/lib/surface.ts → L8-L12 ?lab=1 纯前端开关无服务端校验，任何访客可开知识库面板｜确认是否需门控
- [DECISION] .gitleaks.toml → L20-L27 全局路径放行 docs/evidence 与 test 目录，真实凭据落此即漏检｜确认合成值承诺是否可信
- [DECISION] platform/.../application-prod.yml (gateway) → CORS 白名单域名不做 DNS 解析即视为非本机，解析到 127.0.0.1 的域名被放行｜确认安全口径

### OBS
- [OBS] V6/V9/V10 迁移 → payload_json/diff_json/detail_json 均 VARCHAR(4000)，超限直接写入失败｜评估 TEXT 或应用截断
- [OBS] V6__common.sql + replay_outbox.sh → DEAD 重投 attempts=0 无上限，故障事件可能无限重投循环｜下游需幂等，脚本加上限
- [OBS] V8__flashsale.sql → L7 sold 无 sold<=quota CHECK，超卖防线全在应用乐观锁事务内｜知情即可
- [OBS] V2__catalog.sql → 无外键，删书后 cat_session_owners 留孤儿映射需人工清理｜知情即可
- [OBS] V3__wallet.sql → L40 account_code 自由文本无枚举校验，拼错科目标记不报错｜知情即可
- [OBS] V7__quota.sql → L38 idempotency_key 160 字符由应用拼接，超长直接失败｜知情即可
- [OBS] V4__order.sql → L6 product_snapshot_json 上限 2000 字符，快照字段扩张写入失败｜知情即可
- [OBS] V9__recon.sql → 无索引，按 scope/时间检索全表扫描，历史量大会变慢｜知情即可
- [OBS] V1__account.sql → id CHAR(36) 应用生成，updated_at 无 ON UPDATE 全靠应用写入｜知情即可
- [OBS] 多模块 pom → mybatis-spring-boot-starter 4.1.0 在 6 处重复钉版本，升级需逐处同步｜知情即可
- [OBS] app-core/app-gateway pom → springdoc 3.3.0 两处独立维护，存在版本漂移｜知情即可
- [OBS] platform/Dockerfile → 以 root 运行，无 HEALTHCHECK、无 MaxMetaspaceSize｜知情即可
- [OBS] platform/scripts/compose-smoke.sh → 固定口令 Password123 与时间戳用户名，密码策略收紧即失败｜知情即可
- [OBS] platform/scripts/backfill_session_owners.py → urllib 无重试、无分页无并发，大批量失败需整脚本重跑（409 幂等）｜知情即可
- [OBS] src/novel_harness/book.py → L63-L64 _line_cache/_full_text 无淘汰，整书文本一次性常驻内存｜知情即可
- [OBS] src/novel_harness/__init__.py → 版本 0.2.0 与 pyproject 重复声明，无一致性校验｜知情即可
- [OBS] web/src/types.ts → 封闭状态联合，后端新增 BookRecord.status 前端静默落入"在读"默认文案｜知情即可
- [OBS] web/src/components/LibraryView.tsx → L64-L71 仅 .txt/.md、80MB 限制在前端，未见服务端校验证据｜知情即可
- [OBS] web/src/main.tsx → L6 无 ErrorBoundary，任一子树渲染异常整页空白｜知情即可
- [OBS] web/src/App.tsx → L28-L32 getHealth 失败被空 catch 吞掉，模型配置问题仅间接暴露｜知情即可
- [OBS] pyproject.toml → fastapi/uvicorn/pytest 仅下界无锁定，CI 内上游小版本漂移直接进入｜知情即可

---

## 与既有已知项的关系

- 本轮用户已排除项（不实施）：B3 prod overlay MySQL 口令默认值、B4 备份保留口径（backup.sh -mtime +7 与冻结 RESOURCE_BUDGET"常驻 2 份"冲突，三对一待拍板）；backup.sh 两项 FIX-NOW 处于该区，暂缓。
- 与 G0 残余重叠：JobRegistry 失败告警升级（#23）与 G0-L 观察项"job 告警"同源；CORS 域名 DNS 解析口径与 G0-O CORS 精确匹配规范相关，升级需重冻结。
- 冻结文档三冲突（先前已报告）：备份保留口径、ARCHITECTURE_foundation §12 资源表与 compose 实际限额六项不一致、DECISIONS V2-D04 幽灵坐标（ShedLock/testcontainers-kafka/testcontainers-redis 零引用）。
