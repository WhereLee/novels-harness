# src/bookfriend/harness/api/contract.py
- sha256: 0d02cd819eaf383f01e28696889b1b2683a93a7da5cc164d363750725f6b2fcb
- category: code
- loc: 187
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 生成机器可读的投影/流契约元数据与契约夹具（fixture）。
- 由投影注册表推导各投影键的 stateVersion、viewSchema 与快照/补丁条目。
- 声明 jobs 与 activations 两个扩展的键、视图 schema 与实现归属。

## 关键实现
- `CONTRACT_VERSION`（L11）为 1；`EXTENSIONS`（L12-L30）描述 jobs（jobCatalog 键）与 activations（subagentCatalog/subagentRun 键）的 owner、stateVersion、实现版本。
- `view_schema`（L33-L34）：拼出 `{key}.v{state_version}` 命名。
- `projection_entries`（L37-L50）：遍历注册表投影，生成 key/stateVersion/viewSchema/value 字典，value 取自传入 views。
- `snapshot_contract`（L53-L67）：组装 contractVersion、sessionId、seq、header 与全部投影条目。
- `patch_entries`（L70-L93）：按可选 keys 过滤，且跳过与 previous 值相等的投影，生成增量补丁列表。
- `fixture_frames`（L96-L128）：给出 client（open/accept/cancel）与 server（open/item/end/error）四类帧样例；item 帧内嵌 transcript v2 补丁。
- `build_contract_fixture`（L131-L163）：基于 default_registry 生成完整夹具，含 frames、snapshot、patchShape 模板与排序后的 ERROR_CODES。
- `write_contract_fixture`（L166-L174）：以 UTF-8、indent=2、ensure_ascii=False 写 JSON 并补换行。

## 依赖与契约
- 依赖 `..projection.registry` 的 ProjectionRegistry/default_registry 与 `.protocol` 的 ERROR_CODES。
- 协议契约：帧类型 open/accept/cancel（client）与 open/item/end/error（server）；补丁字段 key/stateVersion/viewSchema/value。
- 夹具来源字段 generatedFrom 指向 docs/dsh-wiki/11-api-client.md（L135）。

## 风险与边界
- `fixture_frames` 中 minimal 快照仅含 contractVersion/seq/projections，未含 sessionId/header，与 `snapshot_contract` 结构不完全一致，夹具消费方需容忍差异。
- `patchShape` 使用字符串占位符，非可执行示例。
- 未发现其他显式风险。
