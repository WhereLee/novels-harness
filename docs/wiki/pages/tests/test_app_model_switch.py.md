# tests/test_app_model_switch.py
- sha256: 422641d49a99e5e7f0c8dede25eccdc86f9dc01411ce00a78ae8dafc93e9f92d
- category: test
- loc: 188
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 ProductionHarness 的模型清单与别名切换：可用性由 key 决定、路由计划随别名变化。
- 验证切换持久化到 data/settings.json 并在新实例加载。
- 验证未知别名与未配置 key 的拒绝、忙碌会话拒绝切换、空闲运行时被关闭。
- 验证已保存别名在 key 缺失时回退，以及 /api/models 路由的 HTTP 映射（400/409）。

## 关键实现
- `StubLibrary`（L16-L24）：最小 Library 替身，list/get 只返回单个 BookRecord。
- `make_harness`（L27-L47）：monkeypatch 设置 MIMO/DEEPSEEK key、清空 BOOKFRIEND_MODEL/FALLBACK，按需设置别名；构造 book-1 记录与 ProductionHarness。
- `test_models_overview_lists_keyed_models`（L50-L65）：overview.current 为 mimo-flash，别名列表为 mimo-flash/mimo-pro/deepseek-flash/deepseek-pro 且全部 available；deepseek 显示名 "DeepSeek Flash"；默认路由为 (mimo, mimo-v2.6-flash) 与 (mimo-chat, mimo-v2.6-flash)。
- `test_set_model_switches_routes_and_persists`（L67-L88）：切到 deepseek-flash 后路由为 (deepseek-chat, deepseek-flash)/(deepseek, deepseek-flash)；settings.json 内容为 {"modelAlias": "deepseek-flash"}；重开 harness 后别名与首路由保持。
- `test_set_model_rejects_unknown_and_unconfigured`（L90-L107）：未知别名与 deepseek key 为空时均抛 ValueError 且别名不变；overview 中该模型 available=False。
- `test_set_model_refuses_busy_and_closes_idle_runtime`（L110-L140）：注入 busy=True 运行时触发 SessionBusy 且不弹出现有运行时；空闲运行时 close 被调用、从 _runtimes 移除，但 service.session 仍可取到。
- `test_saved_alias_with_missing_key_falls_back`（L143-L147）：保存 deepseek-flash 后以空 key 重建，回退到 mimo-flash。
- `test_routes_expose_models_and_map_errors`（L150-L188）：GET /api/models 200；POST /api/models/select 成功 200；空别名与未知别名 400；BusyHarness 抛 SessionBusy 映射 409。

## 依赖与契约
- 依赖 bookfriend.app.routes.create_production_router、bookfriend.app.runtime（ProductionHarness、SessionBusy）、bookfriend.library.BookRecord，以及 fastapi TestClient。
- 环境契约：MIMO_API_KEY、DEEPSEEK_API_KEY、BOOKFRIEND_MODEL、BOOKFRIEND_FALLBACK_MODEL；持久化文件 <data_root>/settings.json。
- 使用 monkeypatch 隔离环境；数据目录为 tmp_path/data。

## 风险与边界
- 直接注入 `harness._runtimes[session_id]` 私有字典并伪造 SimpleNamespace，内部结构变化会破坏用例。
- 断言别名顺序与路由 provider/model 字符串（mimo-v2.6-flash、deepseek-chat），模型目录调整需同步。
- 未覆盖多会话部分空闲时的切换行为与设置文件损坏的回退路径。
