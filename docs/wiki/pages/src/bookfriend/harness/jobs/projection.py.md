# src/bookfriend/harness/jobs/projection.py
- sha256: 140f130c8e5ba342e480fd286a711b0ab5e1eac1b02c71f45439c8265e4c0d18
- category: code
- loc: 86
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义 `jobCatalog` 投影：把一条会话日志里登记的 job 折叠成一份目录视图（roster）。
- 以"首次结算胜出"的规则处理 `job/registered` 与 `job/settled` 两类事件。
- 提供 `jobs_registry()`，在子代理投影之外追加 job 目录投影，供 API 层构造服务。

## 关键实现
- `_row`（L12-L24）：从注册事件 data 取 jobId/kind/label/startedAt，固定 `status="running"`，finishedAt/cause/detail/producerReported 置 None；startedAt 缺省填 0（L18）。
- `JobCatalogProjection`（L27-L73）：frozen dataclass，`key = "jobCatalog"`（L31）、`state_version = 1`（L32）。
- `init`（L34-L35）：初始状态为 `{"inherited": inherited_event_count, "jobs": []}`，用继承事件数作为起点水位。
- `apply`（L37-L70）：`event.seq < state["inherited"]` 时直接返回原状态（L38-L39），即继承的日志片段不计入本投影。
- `job/registered` 分支（L40-L45）：同 jobId 已存在则忽略（L42-L43），否则追加 `_row`（L44）。
- `job/settled` 分支（L46-L69）：只改写 status 仍为 running 的行（L51），写入 status/finishedAt（缺省用 event.time，L59-L60）/cause/detail/producerReported；无命中行则返回原状态（L67-L68）。
- `view`（L72-L73）：输出 `{"jobs": [...]}`，对每行做浅拷贝。

## 依赖与契约
- 导入 `ProjectionRegistry`（L8）与 `SessionEvent`/`SessionHeader`（L9），遵守 registry.py 定义的 init/apply/view 纯折叠契约。
- 读取的事件载荷键为 camelCase：jobId、kind、label、startedAt、status、finishedAt、cause、detail、producerReported。
- `jobs_registry`（L76-L83）：函数内延迟导入 `subagent_registry()`（L79），在其基础上 `register(JobCatalogProjection())`（L82），因此投影键集合含两个子代理键与 jobCatalog。
- 调用方：包级导出见 `jobs/__init__.py` L10；测试 `tests/test_harness_v1_09b_api.py`、`tests/test_harness_v1_09b_projection.py` 用 `jobs_registry()` 构造服务。

## 风险与边界
- `apply` 直接下标 `state["inherited"]`（L38），若外部传入不合规的 state 会抛 KeyError；本文件不校验 state 形状。
- `job/settled` 先于 `job/registered` 到达时无行可改，事件被静默丢弃（L67-L68），目录不补录该 job。
- `_row` 用 `str()` 强制转换 jobId/kind（L16-L17），缺失值会变成字符串 "None"。
- `startedAt` 缺失补 0（L18），视图层无法区分"未提供"与真实 0。
