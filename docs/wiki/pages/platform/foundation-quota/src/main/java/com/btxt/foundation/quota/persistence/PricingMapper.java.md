# platform/foundation-quota/src/main/java/com/btxt/foundation/quota/persistence/PricingMapper.java

- sha256: 670f634e4522ad24de8955bd0fe4168bf407baedb1db0b834df9a1e36c30a53c
- category: code
- loc: 21
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

计价规则的只读映射：从 `qt_pricing_rules` 中挑出当前生效的默认规则（按生效时间倒序取第一条），供额度结算按模型单价折算 credits。

## 关键实现

- 唯一方法 `findDefault`（L10-L20）：无参数，返回单个 `PricingRule`。
- 取列（L11-L15）：`id, provider, model, input_credits_per_k AS inputCreditsPerK, output_credits_per_k AS outputCreditsPerK, reasoning_credits_per_k AS reasoningCreditsPerK, cached_credits_per_k AS cachedCreditsPerK`。
- 过滤（L16）：`WHERE active = TRUE`，用布尔列而非状态字符串。
- 排序与截断（L17-L18）：`ORDER BY effective_from DESC, id DESC LIMIT 1`，同生效时间时以更晚插入的记录优先。
- 结果（L20）：无行时返回 null，接口未声明 `Optional`。

## 依赖与契约

映射到 `com.btxt.foundation.quota.domain.PricingRule`（7 个字段，单价单位是"每千 token 的 credits"）。表 `qt_pricing_rules` 至少需 `active`、`effective_from`、`id` 三列支撑排序与过滤。`@Mapper` 由 `MyBatisConfig` 的注解扫描注册；调用方是额度计价逻辑（不在本文件）。

## 风险与边界

- 不加 `effective_from <= now` 条件：未来生效的规则也会被选中，只要它是 active 中排序最靠前的一条。
- 全局唯一默认规则，忽略 `provider`/`model` 入参，多模型差异化定价无法通过本方法表达。
- 返回可能为 null，调用方必须自行兜底，否则会在拆箱或字段访问处触发空指针。
- 无缓存，每次计价都回源查询；规则热更新窗口完全由数据库决定。
