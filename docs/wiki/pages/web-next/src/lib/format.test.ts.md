# web-next/src/lib/format.test.ts
- sha256: c900b26825a085f00a6d45a4ae62862c719d00740de30f534656d29e4346d0c8
- category: code
- loc: 17
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
`formatElapsed` 的单元测试：锁定「不足 1 秒不显示」与「不足 1 分钟用秒、超过 1 分钟用分:秒」两类边界。

## 关键实现
- 导入（L1-L3）：`vitest` 的 `describe/expect/it` 与 `./format` 的 `formatElapsed`。
- `hides the timer before one second`（L6-L9）：`formatElapsed(0)` 与 `formatElapsed(999)` 均断言为空串，即门槛为 1000ms。
- `shows seconds under a minute and m:ss above`（L11-L16）：`1_000 → "1 秒"`、`59_900 → "59 秒"`（向下取整）、`65_000 → "1:05"`（秒补零）、`3_600_000 → "60:00"`（分钟不设上限）。

## 依赖与契约
- 由 `vitest run`（`package.json` 的 test 脚本）执行；`vite.config.ts` L7-L9 排除 `e2e/**`，本文件在 `src` 内故被收集。
- 断言口径与被测实现的 `Math.floor(ms/1000)` 与 `padStart(2, "0")` 完全对应，构成该函数的回归基线。

## 风险与边界
- 仅覆盖 `formatElapsed`，`format.ts` 中 `formatCount`、`formatDate`、`formatRelative`、`groupLabel` 无对应断言（本文件未包含）。
- 未覆盖负数、`Infinity`、`NaN` 输入，虽然实现分别有 `< 1000` 与 `Number.isFinite` 守卫，但行为未被锁定。
- 依赖运行时本地时区无关，因被测函数不涉及日期。
