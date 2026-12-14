# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/wallet/WalletController.java

- sha256: 5ee4f8fad0105a8249b38e98a0caaefd83ba46179307f8b1e4a861d1072648ef
- category: code
- loc: 43
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`GET /api/wallet` 的只读查询端点：从安全上下文取当前用户 id，汇总可用/冻结额度，并把该用户的额度批次列表压平成视图对象返回。

## 关键实现

- 类映射（L13-L14）：`@RestController` + `@RequestMapping("/api/wallet")`，构造注入 `WalletService`（L19-L21）。
- `wallet(Authentication)`（L23-L31）：`CurrentUser.id(authentication)` 取 userId（L25）。
- 空账户兜底（L26-L30）：`wallet.account(userId)` 返回 null 时可用/冻结额度均回填 0，而不是报 404。
- 批次投影（L30）：`wallet.lots(userId).stream().map(LotView::from).toList()`，直接返回全部批次。
- `WalletView`（L33-L34）：`availableCredits`、`frozenCredits`、`lots` 三段结构。
- `LotView`（L36-L42）：`id/sourceOrderId/grantedCredits/consumedCredits/status`；`from` 为包内静态方法，逐字段搬运，不暴露 `userId/createdAt`。

评估：端点无参数、无分页、无状态过滤，纯读。

## 依赖与契约

依赖 `com.btxt.foundation.core.auth.CurrentUser`（把 JWT subject 解析为 long，强制转换为 `JwtAuthenticationToken`）、`WalletService.account/lots`、`WalletAccount`、`CreditLot`。响应字段为 Java record 组件名（camelCase），客户端按此 JSON 结构读取；需要请求已通过 Bearer 认证，否则 `CurrentUser` 的强制类型转换会失败。

## 风险与边界

- `account == null` 与"额度为 0"在响应上不可区分，客户端无法判断钱包是否已初始化。
- 无论账户是否存在都会执行 `lots` 查询，空账户场景多一次数据库访问。
- 批次列表缺少分页与状态过滤，`status` 为原始字符串，已退款/已耗尽的批次同样返回。
- `LotView.from` 丢弃 `userId/createdAt`，若前端需要批次时间需改本类。
