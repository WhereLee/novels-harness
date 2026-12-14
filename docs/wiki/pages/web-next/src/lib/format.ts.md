# web-next/src/lib/format.ts
- sha256: c42f0b049b572ff56d31150aca5a976eead2eba20ee7fa587a4de96ed0e8bad2
- category: code
- loc: 57
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
无副作用的展示格式化工具集：计数（万/亿）、短日期、耗时、相对时间与会话分组标签。

## 关键实现
- `formatCount`（L1-L6）：非数字或 NaN 返回「—」；≥1 亿显示 `${x/1e8} 亿`，≥1 万显示 `${x/1e4} 万`，均保留 1 位小数；否则 `toLocaleString("zh-CN")`。
- `formatDate`（L8-L16）：空值或非法日期返回空串；否则用 `Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric" })`。
- `formatElapsed`（L18-L25）：非有限数或 <1000ms 返回空串；否则按秒向下取整，<1 分钟输出「N 秒」，否则输出 `分:补零秒`。
- `formatRelative`（L27-L40）：差值 <1 分钟「刚刚」、<1 小时「N 分钟前」、<1 天「N 小时前」、<7 天「N 天前」，更早回退 `formatDate`。
- `groupLabel`（L42-L57）：以「今日零点」为锚，≥零点为「今天」，≥零点-24h 为「昨天」，≥零点-7d 为「最近七天」，其余「更早」；空值与非法日期均归「更早」。

## 依赖与契约
- `SessionSidebar.tsx` L3 同时引入 `formatRelative` 与 `groupLabel`，`GROUP_ORDER` 常量与其返回的四类标签严格对应。
- `formatElapsed` 由 `lib/format.test.ts` 覆盖；`TurnProgress.tsx` 自带的 `seconds()`（L14-L16）是另一套实现，未复用本函数。
- 依赖运行环境提供 `Intl` 与 `Date`，无外部库。

## 风险与边界
- `formatRelative`/`groupLabel` 依赖 `Date.now()`，输出随时间变化，属不可缓存的纯展示值；测试仅覆盖 `formatElapsed`。
- `groupLabel` 的「昨天」按「零点减 24 小时」判定，而非日历昨日，跨夏令时或非固定偏移时区边界可能偏差。
- `formatCount` 负数直接走 `toLocaleString`，未特别处理。
