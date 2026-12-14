# tests/test_knowledge.py
- sha256: 4aec93a7f73a94e2985f3d3e21a38c87dfb7c46bea54ebe1bbe37f313fac01ed
- category: test
- loc: 275
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 WikiStore 的创建/提升/搜索、候选修订、状态机（quarantine/archive）与摘要生成。
- 覆盖 PriorStore 的候选重排、提升与取代、active_prior.json 指针维护与回退、800 字上限。
- 覆盖 ProbeStore 的 holdout 过滤与 retire/restore，以及 KnowledgeStore 门面装配。

## 关键实现
- `make_wiki`/`make_prior`/`make_probe`（L20-L68）：提供带章号/偏移/引文的 wiki、先验与探针样本构造器。
- `test_wiki_create_promote_and_search`（L71-L86）：新建为 candidate 且搜索不到；promote 后 status=active、version=2、按"一阳指"与"一灯"均可检索，counts.active=1。
- `test_wiki_update_candidate_and_protect_active`（L88-L100）：upsert_candidate 使 version 递增并替换 claim；active 状态下再 upsert 抛 ValueError。
- `test_wiki_status_transitions_and_digest`（L102-L130）：quarantine 置 disputed 并记 status_reason，可再 promote；archive 后 current.status=archived；已归档隔离抛 ValueError；digest(200) 含"华山论剑"不含已归档的"一灯"。
- `test_wiki_persists_and_skips_corrupt_lines`（L132-L145）：jsonl 首行损坏时仍能读出合法记录。
- `test_wiki_concurrent_creates`（L146-L163）：8 线程并发创建 20 条后条目数为 20。
- `test_prior_create_promote_and_supersede`（L165-L187）：候选按新到旧排列；提升第二个后首个变 superseded，指针文件 prior_id=p2。
- `test_prior_candidate_can_be_revised_but_not_active`（L189-L207）：候选可修订（version+1），提升后再修订抛 ValueError。
- `test_prior_content_limit_and_archive`（L209-L228）：content 超 801 字在构造期即抛 ValueError；archive 后 active 为 None 且指针置 null。
- `test_prior_pointer_falls_back_to_active_record`（L230-L237）：删除指针文件后 active() 仍能从记录折叠出 p1。
- `test_probe_holdout_filter_and_retire`（L240-L266）：默认 cases 排除 holdout，include_holdout=True 才含 holdout-1；retire/restore 可切换可见性。
- `test_knowledge_store_facade`（L269-L275）：wiki/priors/probes 分别为 WikiStore/PriorStore/ProbeStore，root 透传。

## 依赖与契约
- 被测模块：bookfriend.knowledge（KnowledgeStore/WikiStore/PriorStore/ProbeStore/WikiEntry/PriorVersion/ProbeCase）。
- 磁盘契约：wiki.jsonl 行式事件日志、priors.jsonl 与 active_prior.json（{"prior_id": ...}）、probes.jsonl。
- API 契约：create/upsert_candidate/promote/quarantine/archive/current/search/counts/digest；active/candidates/cases/retire/restore。

## 风险与边界
- 并发用例依赖 jsonl 追加的线程安全实现，仅在 20 条规模上验证，未压力测试。
- 状态机只覆盖 archive 后不可 quarantine，未穷举所有非法迁移组合。
- 断言绑定摘要长度参数与先验字符上限 800，常量调整会直接失败。
