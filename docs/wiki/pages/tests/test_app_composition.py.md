# tests/test_app_composition.py
- sha256: 6ae314fa876fa94a6b339a1333c36051d08e461cf3754aeea701bda7794a6e9f
- category: test
- loc: 25
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 compose_app 在给定根目录下的组件装配与共享引用关系。
- 覆盖 load_settings 从环境变量读取的四个配置项与一个默认值。

## 关键实现
- `test_compose_app_wires_components`（L7-L12）：compose_app(tmp_path) 后断言 components.library.root 为 tmp_path；components.harness.library 与 components.library 为同一对象（is 断言，验证共享而非复制）；knowledge_jobs 与 metrics 均非 None。
- `test_settings_read_environment`（L15-L25）：monkeypatch 设置 BOOKFRIEND_LIBRARY_ROOT、BOOKFRIEND_CLAIM_CHECK="on"、BOOKFRIEND_INTERNAL_AUTH_SECRET="secret-value"、BOOKFRIEND_BOOK_CACHE_SIZE="3"；断言 library_root 为 Path、claim_check 为 True（字符串 "on" 转布尔）、internal_auth_secret 原样、book_cache_size 为整数 3。
- 同用例 L25：未设置时 max_upload_bytes 默认 80*1024*1024，验证默认值口径。

## 依赖与契约
- 被测模块：bookfriend.app.compose.compose_app 与 bookfriend.app.settings.load_settings。
- 环境变量契约：BOOKFRIEND_LIBRARY_ROOT（路径）、BOOKFRIEND_CLAIM_CHECK（"on" 视为真）、BOOKFRIEND_INTERNAL_AUTH_SECRET、BOOKFRIEND_BOOK_CACHE_SIZE（整数字符串）。
- fixture：tmp_path 与 monkeypatch，无网络。

## 风险与边界
- 装配用例只在 tmp_path 隔离根下进行，未验证重复调用同一根的幂等性。
- 只用 "on" 覆盖布尔解析，其它真值字符串与非法整数未验证。
- 断言依赖组件属性名 library/harness/knowledge_jobs/metrics，装配结构调整即失败。
