# Python 工程化治理证据（2026-12-13，行为不变）

- 基线：833 passed / 4 skipped（治理前）。
- 组合根：`bookfriend.app.compose.compose_app()` 统一装配 Library、ProductionHarness、KnowledgeJobs、MetricsStore；`server.py` 只做别名与路由挂载。
- 配置对象：`bookfriend.app.settings.load_settings()` 统一读取库根、claim check、内部密钥、上传上限、书缓存大小；环境变量语义不变。
- 分层审计：`bookfriend.architecture` + `scripts/architecture_audit.py` 输出节点/边/违规；门禁策略“冻结基线、禁止新增”。
  - 已登记存量债务（4 环，均在 `tools.py` 枢纽）：book_map↔profile↔harness↔tools；harness↔tools↔domains；harness↔tools；harness↔tools↔usage。
  - `domains → harness` 为插件实现契约方向，不视为违规；禁止 `app→server`、`harness→app`、`domains→app/server`、非入口→server。
- 测试：`tests/test_architecture_layers.py`（无新增违规 + 基线精确匹配）、`tests/test_app_composition.py`（装配/环境读取）、`tests/test_contract_c0_vectors.py`（与 Java 完全一致的 C0/C2 向量）。
- 复核：843 passed / 4 skipped；`ruff check src tests scripts` 全绿。
- V1 门禁：`python scripts/v1_11b_gate.py` checks 全 passed（pytest 843、ruff、evidence audit、conformance、recovery、e2e、perf、ledger）；因工作树未提交 provenance 显示 dirty=true，合并前需在干净树重跑。
- 已知偶发：门禁第一次运行出现 `test_dispose_interrupts_child` 时序失败（存量 harness 并发测试，与本治理无关），立即全量重跑与门禁重跑均通过；已记录不改行为。
- 顺带修复：`docs/dsh-wiki/15-current-gap.md` 对 `prompts.py` 的过期行号（136-148 → 130-142）。
