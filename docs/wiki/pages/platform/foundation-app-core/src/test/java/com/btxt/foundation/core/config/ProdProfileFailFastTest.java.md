# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/config/ProdProfileFailFastTest.java

- sha256: 59b715f508bf01362d36dc13a3580fee087007710b63e578a8635f0d9fd8c91a
- category: test
- loc: 142
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

核心模块侧的契约 §10 守卫测试：prod 下 `BTXT_JWT_SECRET` 与 `BOOKFRIEND_INTERNAL_AUTH_SECRET` 缺失、空白或为公开 dev 占位值时启动失败；非 prod 保持宽松。负控制用 `ApplicationContextRunner`，不依赖 MySQL（L13-L16 类注释）。

## 关键实现

- `prodRunner()`（L22-L25）：`ApplicationContextRunner` + initializer 激活 `prod`。
- 上下文级：`SecurityConfig` 配 dev 默认 JWT 或空白 JWT 均 `hasFailed()` 且根因消息含 `BTXT_JWT_SECRET`（L27-L51）。
- 构造级正/负：`SecurityConfig(prod, PROD_SECRET)` 不抛（L53-L58）；dev 下 dev 默认值与 `""` 均不抛（L60-L65）；prod 强密钥再断言一次不抛（L94-L99）。
- 占位值参数化（L70-L83）：`dev-secret`、`change-me`、空白、`dev-only-*` 及大小写/空格变体共 11 例，断言消息同时含 `BTXT_JWT_SECRET`、`dev-secret`、`change-me`、`dev-only*`；`null` 另测（L85-L92）。
- 非 prod 不误杀（L101-L112）：`dev-secret`、`change-me`、`null`、`DEV-SECRET`、`Change-Me`、`DEV-ONLY-*` 在默认 profile 下均不抛。
- 内部密钥：`InternalHmacFilter` 缺 `btxt.internal.secret` 时上下文失败且消息含 `BOOKFRIEND_INTERNAL_AUTH_SECRET`（L114-L124）；提供后 `hasNotFailed()` 且 `hasSingleBean`（L126-L135）；dev 下空密钥不抛（L137-L141）。

## 依赖与契约

依赖核心 `config.SecurityConfig` 与 `internal.InternalHmacFilter` 的构造签名（`(Environment, secret)` 与 `(String secret, Environment)`）。上下文级用例通过 `withPropertyValues` 写入 `btxt.security.jwt-secret`、`btxt.internal.secret`。不启 Web 服务、不连数据库，故可与容器类 IT 并行。

## 风险与边界

- `securityConfigGuardPassesWhenProdAndSecretProvided` 与 `securityConfigPassesStrongSecretInProd` 断言同一意图（prod 强密钥不抛），属重复覆盖，收益有限。
- 断言耦合中英文提示词（`dev-only*` 等），文案调整即失败。
- 参数化只覆盖空白字符串与已知占位串，未覆盖仅换行、不可见字符等形态。
- `InternalHmacFilter` 上下文级用例只验证启动成功/失败，未验证 dev 下直通与 prod 下验签的运行期差异（该行为在 `InternalHmacFilterProfileTest` 覆盖）。
