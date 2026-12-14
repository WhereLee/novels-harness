# tests/test_architecture_layers.py
- sha256: d435f89c404d48ba3465b8964199a3d2c4a096f7940704ea18cd634934592340
- category: test
- loc: 24
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 以架构扫描器对 src 做分层依赖审计，防止引入新的层次违规。
- 锁定已接受的历史违规基线，要求债务集合与常量完全相等。
- 验证扫描覆盖核心层节点（bookfriend.app 与 bookfriend.harness）。

## 关键实现
- L9 与 L15、L21 各自通过 `Path(__file__).resolve().parents[1] / "src"` 定位源码根，再调用 scan(root) 与 summarize 得到报告。
- `test_no_new_layering_violations`（L8-L11）：report["new_violations"] 必须为空列表，断言消息直接回传违规详情。
- `test_baseline_debt_is_exact`（L14-L17）：report["violations"] 的集合必须与 ACCEPTED_BASELINE 的集合相等，任何新增或偿还违规都会失败，迫使基线同步更新。
- `test_audit_covers_core_layers`（L20-L24）：report["nodes"] 包含 bookfriend.app 与 bookfriend.harness，防止扫描范围意外缩水。

## 依赖与契约
- 被测模块：bookfriend.architecture 的 ACCEPTED_BASELINE 常量与 scan/summarize 函数。
- 输入为仓库 src 目录下的 Python 包，报告结构契约包含 new_violations、violations、nodes 三个键。
- 无 fixture、网络或数据库依赖。

## 风险与边界
- 用例依赖真实仓库目录树，基线常量与代码同步演进，重命名包即失败。
- 扫描为静态分析，无法发现运行期动态导入形成的层次违规。
- 断言只比较集合，不校验违规条目内的行号或消息细节。
