# src/bookfriend/app/compose.py
- sha256: c3ea53007c7a8d7275ce06550c9d77ae9de3e97f88ea38b7ffbdaea63ad4c173
- category: code
- loc: 30
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 组合应用所需的核心组件：书库、生产 harness、知识作业与指标存储。
- 以单一函数承载装配顺序，避免服务端模块内散落构造逻辑。
- 以不可变容器 `AppComponents` 返回装配结果，便于测试替换与断言。

## 关键实现
- `AppComponents`（L13-L18）：frozen + slots 数据类，字段为 `library`、`harness`、`knowledge_jobs`、`metrics`。
- `compose_app`（L21-L30）：先建 `Library(library_root)`（L22），再建 `ProductionHarness(library)`（L23），随后调用 `harness.jobs.attach_controller()`（L24）把作业注册表接入控制器。
- 返回时构造 `KnowledgeJobs(harness.jobs)`（L28）——知识作业复用同一个作业注册表；`MetricsStore()`（L29）无参构造。

## 依赖与契约
- 导入 `KnowledgeJobs`（L6）、`Library`（L7）、`MetricsStore`（L8）与同包 `ProductionHarness`（L10）。
- 装配契约：`harness.jobs` 必须在构造 `KnowledgeJobs` 之前存在，且 `attach_controller()` 先于返回执行，否则作业无法被 API 控制。
- 调用方：`server.py` L27 导入、L146 执行 `_components = compose_app(LIBRARY_ROOT)`；`tests/test_app_composition.py` L8 以临时目录调用并断言装配结果。
- 入参只有书库根路径，其余依赖由构造函数内部决定，无注入点。

## 风险与边界
- 依赖全部为具体类而非协议，测试只能整体替换 `AppComponents`，无法单独替换其中某项。
- `attach_controller()` 的副作用（注册控制器）在装配期立即发生，本文件不校验重复调用是否幂等。
- 无异常处理：任一步构造失败都会让服务启动中止，缺少分步诊断信息。
- `AppComponents` 为 frozen 但内部对象均可变，冻结只保护字段重绑定。
