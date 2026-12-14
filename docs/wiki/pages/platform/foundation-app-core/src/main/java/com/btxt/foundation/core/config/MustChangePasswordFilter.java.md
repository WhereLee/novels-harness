# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/config/MustChangePasswordFilter.java

- sha256: 61f016730e51803b1fa51dee9dd69b9a87b99f71f2e2d161fa027c51de1c34ff
- category: code
- loc: 36
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

强制改密闸门：对携带 `must_change_password=true` 的已认证 JWT 请求，除改密与登出两个端点外一律返回 403，并直接写出统一错误结构，阻止初始密码账号继续使用其他功能。

## 关键实现

- 基类（L14）：继承 `OncePerRequestFilter`，每个请求只判定一次。
- 白名单（L16-L18）：`/api/auth/change-password`、`/api/auth/logout` 两条 URI 精确匹配。
- 判定（L23-L26）：仅当认证是 `JwtAuthenticationToken`、claim `must_change_password` 为 `Boolean.TRUE`、且请求 URI 不在白名单时拦截；无认证或非 JWT 认证直接放行。
- 拒绝响应（L27-L32）：`403`、`application/json;charset=UTF-8`，手写 JSON `{"code":"PASSWORD_CHANGE_REQUIRED","message":"请先修改初始密码","detail":"must_change_password","requestId":""}`。
- 放行（L34）：`filterChain.doFilter`。

## 依赖与契约

依赖 Spring Security 的 `JwtAuthenticationToken` 与 `SecurityContextHolder` 已填充的认证信息；在 `SecurityConfig` 中以 `addFilterAfter(new MustChangePasswordFilter(), BearerTokenAuthenticationFilter.class)` 注册（同模块配置类 L83），因此顺序上必定晚于 Bearer 认证。claim 名与 `JwtIssuer` 签发侧一致；错误结构需与 `ApiError` 的四字段保持同形。

## 风险与边界

- 白名单用 `getRequestURI()` 精确匹配，不剥离 context-path，也不容忍尾斜杠或大小写差异；部署在非根 context-path 时改密接口会被自身拦截。
- 响应体为手写字符串，`requestId` 恒为空，与统一异常处理器的链路追踪字段不一致。
- 只校验 claim 布尔值，不复查数据库中的当前状态；令牌签发后即使已完成改密，旧令牌仍会被拒（反之亦然）。
- 未区分 HTTP 方法，OPTIONS 预检请求若带认证头同样会被 403。
