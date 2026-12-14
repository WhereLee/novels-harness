# tests/test_harness_v1_08b_registry.py
- sha256: d43a0cc9d90f13d468fb0aa6eb493f197269c841c57c6dc2a6c531e064b5375a
- category: test
- loc: 63
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 校验默认投影注册表与子代理注册表的键集合与契约常量 BASE/EXTENSION/PROJECTION_KEYS 一致。
- 校验 EXTENSIONS 中 activations 与 jobs 的归属方、键列表与 viewSchema 命名。
- 校验磁盘契约 fixture 保持基础投影并把扩展声明放在 extensions 区。

## 关键实现
- `test_project_keys_split_matches_default_and_subagent_registries`（L16-L27）：默认注册表键集合等于 BASE_PROJECTION_KEYS；子代理注册表多出的键恰为 subagentCatalog 与 subagentRun；子代理键集合包含于 PROJECTION_KEYS，且 PROJECTION_KEYS 等于 BASE 与 EXTENSION 的并集。
- `test_contract_extensions_pin_the_subagent_keys`（L29-L39）：activations.owner 为 V1-08、keys 为两子代理键、每个键的 viewSchemas 等于 view_schema(key,1)、implementedIn 为 V1-08a；jobs.owner 为 V1-09；两个扩展键集合的并集等于 EXTENSION_PROJECTION_KEYS。
- `test_fixture_keeps_the_base_contract_and_declares_the_extension`（L42-L52）：读取 docs/harness-v1/V1-06-contract.json，断言 projections 恰为基础键集合、extensions 等于 EXTENSIONS、activations.keys 与 jobs.keys（jobCatalog）具体值。
- `test_subagent_projection_state_versions`（L55-L63）：两个子代理投影的 state_version 均为 1。

## 依赖与契约
- 被测模块：bookfriend.harness.api 的投影键常量与 view_schema、bookfriend.harness.projection.registry.default_registry、bookfriend.harness.subagent.subagent_registry。
- 磁盘契约：docs/harness-v1/V1-06-contract.json，以相对路径 open 读取，依赖 CWD 为仓库根。

## 风险与边界
- 契约 JSON 用相对路径打开（L43-L45），换工作目录即失败。
- 断言硬编码 owner、implementedIn 与键名，扩展重命名需同步多处。
- 只校验键与版本号，未校验子代理投影的实际值结构。
