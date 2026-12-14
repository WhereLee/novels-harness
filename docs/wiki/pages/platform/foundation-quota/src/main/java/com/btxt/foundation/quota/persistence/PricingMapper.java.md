# platform/foundation-quota/src/main/java/com/btxt/foundation/quota/persistence/PricingMapper.java

- sha256: 4ef2a99e7b6f5f0081f75b57c4ac7c0f1c6aa8f104bb648e6cdd8f65078cc5a4
- category: code
- loc: 38
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

计价规则的只读映射：从 `qt_pricing_rules` 中按 (provider, model) 挑当前生效规则，并提供全局默认规则查询，供额度结算按模型单价折算 credits。V11 起支持模型差异化定价。

## 关键实现

- 取列（L12-L17）：`id, provider, model, input_credits_per_k AS inputCreditsPerK, output_credits_per_k AS outputCreditsPerK, reasoning_credits_per_k AS reasoningCreditsPerK, cached_credits_per_k AS cachedCreditsPerK`，两方法共用 `COLUMNS`。
- `findForModel`（L19-L27）：入参 provider 与 model（`@Param` 显式绑定），过滤 `active = TRUE AND effective_from <= #{now}` 且精确匹配 `provider = #{provider} AND model = #{model}`，`ORDER BY effective_from DESC, id DESC LIMIT 1` 取最新一条。
- `findDefault`（L29-L36）：同样带 `effective_from <= #{now}` 时间过滤，但条件固定 `provider = 'default' AND model = 'default'`，排序截断同上；无参（now 由调用方传入）。
- 结果（L27/L36）：无行时返回 null，接口未声明 `Optional`。

## 依赖与契约

映射到 `com.btxt.foundation.quota.domain.PricingRule`（7 个字段，单价单位是"每千 token 的 credits"）。表 `qt_pricing_rules`（迁移 V7 建、V11 充值模型行）需 `active`、`effective_from` 两列支撑过滤与排序。`@Mapper` 由 `MyBatisConfig` 的注解扫描注册；调用方是 `QuotaService`——`findDefault` 用于 `actualCredits` 的兜底规则与 `estimateFor` 的 token 估算，`findForModel` 仅在命令带 provider/model（估算时两者非空）时覆盖默认规则。

## 风险与边界

- 两个查询都带 `effective_from <= #{now}`：未来生效的规则不会被选中（修复了旧版无时间过滤的问题），但生效时刻由调用方传入的 `now` 决定，`settle` 与 `reserve` 各自取 `LocalDateTime.now(clock)`，跨钟差窗口内可能取到不同规则。
- `findForModel` 要求 provider/model 与库中字符串精确相等（区分大小写，取决于列 collation）；找不到时调用方回落默认规则，不报错。
- 返回可能为 null，调用方必须自行兜底，否则会在字段访问处触发空指针。
- 无缓存，每次计价都回源查询；规则热更新窗口完全由数据库决定。
