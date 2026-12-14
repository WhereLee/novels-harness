# scripts/v1_09b_demo.py

- sha256: 7f0ec5f90c70b371786988742a16b319c06048b7fbfb13bb043e6f40f6ca5a60
- category: code
- loc: 621
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-09b 消费方演示：把 job 控制面暴露为 HTTP（roster/detail/output/kill），用 TestClient 在进程内跑完整场景并写 `docs/harness-v1/V1-09b-demo.json`；`--serve` 用 uvicorn 在 `--port`（默认 8000）托管同一世界并开启 mux trace，供内置浏览器验证。全部脚本化，无网络与凭据。

## 关键实现

- `World`（L199-L270）：装配 `AgentLoop`、`JobRegistry(pump_poll_ms=10)`、`attach_controller()`、`JobsNotifier.watch_agent(root)`、`register_job_tools`；`HarnessSessionService(registry=jobs_registry())` 注册根会话，`JobControlService` 作为控制面。`start_stats_job` 用 `gated_run` 产出两段输出（stderr 一段）与 `progress="1/3"`（L228-L245），`start_quick_job` 立即结算（L247-L255）；`shutdown` 先置所有 gate 再 `dispose_all`（L267-L270）。
- HTTP 面（L285-L338）：`create_app(service, trace=..., jobs=world.control)`；补 `/api/demo/gate/{name}`、`POST .../messages`、`GET /api/demo/state`；有 `web-next/dist/index.html` 时挂 `/assets` 与带 `is_relative_to` 守卫的 SPA 兜底。
- 契约与快照（L350-L389）：断言 `EXTENSIONS["jobs"]` 为 stateVersion 1、keys 为 `["jobCatalog"]` 且 `jobCatalog` 在 `PROJECTION_KEYS` 中；会话快照 projections 里的运行中 job 行、roster 的 `source=="live"`、`progress=="1/3"`、`output.total>0`，以及详情接口读到同一行。
- 输出语义（L390-L412）：连续三次（含 `from=0` 与模型 `registry.read` 之后）读取 output 必须返回相同 2 个 chunk 且首个含 `chapter 1: 1204 lines`，证明读取非消耗、可重复。
- 杀停与通知（L413-L467）：`POST .../kill` 返回 `outcome=="requested"`，状态转 `killed` 且 detail 含 "cancelled by the user"；人类 kill 仍应唤醒 owner（恰一条通知）；`patches_since(..., keys=("jobCatalog",))` 中出现 `status=="killed"` 的替换补丁；再次 kill 返回 `already-finished`。
- 栅栏与过滤（L468-L506）：他人 owner 的 job 在本会话返回 404 `JOB_NOT_FOUND`，而在其自身会话可读；无 owner 的 job 出现在会话 roster；`status=killed` 过滤后仅剩被 kill 的 id。
- 重启与鉴权（L507-L571）：新建 `HarnessSessionService`+空 `JobRegistry` 的 app 读 roster 时该 job `source=="durable"`、`status=="killed"`，output 返回 404 `JOB_OUTPUT_UNAVAILABLE`；`recover` 后孤儿 job 显示 `failed` 且 detail 以 `orphaned:` 开头；`http_principal="guest"` 返回 403；未注入 jobs 的 app 返回 404 `NOT_CONFIGURED`。
- `main`（L592-L621）：`mkdtemp("v1-09b-demo-")` 建工作区；`--serve` 先启动 quick+stats 两个 job 再带 trace 阻塞运行；`finally` 统一 `world.shutdown()`；产物含 `jobs` id 映射与 `verdict`，失败明细逐条打印。

## 依赖与契约

依赖 fastapi/uvicorn、`bookfriend.harness.api.{HarnessSessionService,JobControlService}`、`api.contract.EXTENSIONS`、`api.protocol.PROJECTION_KEYS`、`create_app(service, trace=, jobs=, http_principal=)`、`bookfriend.harness.jobs.{JobRegistry,JobSpec,JobRun,JobsNotifier,jobs_registry,register_job_tools}` 与 `harness.{agent,agent.inbox,llm,session,tools}`（L24-L63）。`sys.path` 插入 `<root>/src`（L22）。写 `V1-09b-demo.json`；serve 模式清空并追加 `V1-09b-trace.jsonl`（L286-L288、L273-L282）；`DSH_COMMIT` 仅写入产物（L70、L575）。

## 风险与边界

- 临时工作区 `mkdtemp` 未删除（L598，无 `rmtree`），重复运行会累积。
- `--serve` 模式下 stats job 由 gate 阻塞直到进程退出（gate 仅在 `world.shutdown` 中释放），页面在进程存续期间只能看到 running 态。
- 多数断言依赖固定字符串与错误码（"cancelled by the user"、`JOB_NOT_FOUND`、`JOB_OUTPUT_UNAVAILABLE`、`NOT_CONFIGURED`、`orphaned:`），文案或码值变更会同时打破多处检查。
- `wait_until` 默认 8 秒（L80-L86、L357、L416-L433），慢机上以 `AssertionError` 中断且不产出 artifact。
