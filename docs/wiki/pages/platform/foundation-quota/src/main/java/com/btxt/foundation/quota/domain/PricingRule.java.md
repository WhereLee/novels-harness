# platform/foundation-quota/src/main/java/com/btxt/foundation/quota/domain/PricingRule.java

- sha256: e4a25fab82ba617ab0d02f90a1e291e54a2e43ab32a3422e4c6126974ed22c2b
- category: code
- loc: 6
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

计价规则读模型：以 `record` 表达某供应商/模型在四类 token 上的"每千 token 折算额度"单价，用于把用量换算为 credits。

## 关键实现

- 结构（L3-L5）：`record PricingRule(long id, String provider, String model, long inputCreditsPerK, long outputCreditsPerK, long reasoningCreditsPerK, long cachedCreditsPerK)`。
- 规则标识（L3）：`id`、`provider`、`model`——三维定位一条规则。
- 单价（L4-L5）：输入、输出、推理、缓存命中四类，单位统一为"每千 token 的 credits"，与列名 `*_credits_per_k` 对应。
- 无生效时间与 active 标记：这些过滤条件只存在于 `PricingMapper.findDefault` 的 SQL 中，不进入本模型。

## 依赖与契约

依赖 `long` 基础类型，无 import。由 `PricingMapper.findDefault()` 返回（该查询已按 `active`、`effective_from` 过滤并 `LIMIT 1`），因此本记录不携带生效窗口信息，调用方无法判断规则何时生效。额度结算据此对 `Reservation.usageJson` 中的各类 token 数计价，但换算公式不在本文件。

## 风险与边界

- 单价字段无正负与非零校验，0 价或负价规则可被构造并用于结算。
- 记录不含 `effectiveFrom`，一旦规则被选中就无法回溯其生效区间，结算可重复性依赖数据库快照。
- 四类单价缺省（缺失一类时需填 0）会让"未配置"与"免费"无法区分。
- 未发现显式安全风险。
