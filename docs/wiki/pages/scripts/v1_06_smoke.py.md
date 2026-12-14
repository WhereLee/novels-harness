# scripts/v1_06_smoke.py

- sha256: 1f92e6922339e70bb4eee687488625b2b41576f3b79974651d77f11f5f0a15dc
- category: code
- loc: 137
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

S9 接线证明：在进程内用 `HarnessSessionService` + `MuxConnection` + `ProjectionStream` 走一遍 mux 打开/接受、item 投递、丢帧缺口修复与重连（generation 前进），把断言结果写 `docs/harness-v1/V1-06-wiring.json`。运行 `python scripts/v1_06_smoke.py`，退出码 0/1（L133）。

## 关键实现

- 会话与流（L18-L39）：建 `v1-06-wiring` 会话并追加 `turn/start`、`user/message`；`server=MuxConnection(service)`、`client=ProjectionStream("st1")`；`server.handle({"type":"open"...})[0]` 作为快照帧交 `client.open`，随后 `client.accept(...)` 与服务端 `server.handle(accept)` 双向确认。
- 正向帧（L48-L63）：追加 `assistant/message` 后 `server.emit(session.id)` 取帧，逐帧 `client.item` 并收集所有 patch 的 key。
- 缺口修复（L66-L84）：连续追加两条 user/message，`assert [frame["seq"] for frame in ahead] == [4, 5]`（L75）；只投第二帧使客户端返回以 `repair:` 开头的字符串，再以 `server.read_page("st1", client.last_seq)[0]` 取补页交 `client.repair`，最后与 `service.snapshot(session.id)["projections"]` 逐 key 比对值。
- 重连（L87-L101）：新建 `MuxConnection` 重新 open 取新 generation；记录旧 `last_seq`，`client.open(新快照)` 后该值应保持不变（pending），再 `accept` 新 generation。
- 产物与判定（L102-L133）：记录两代 generation、applied 结果、patch key 集合、dropped/repair seq、`repair_matches_snapshot`、`pending_kept_old_seq`、`generation_advanced`、`final_seq`；pass 需 applied 非空 ∧ 含 `transcript` patch ∧ gap 结果以 `repair:` 开头 ∧ generation 前进 ∧ 修复与快照一致 ∧ `client.last_seq == session.seq`；写相对路径 JSON 并打印后返回 0/1。

## 依赖与契约

依赖 `bookfriend.harness.api` 的 `HarnessSessionService/MuxConnection/ProjectionStream` 与 `bookfriend.harness.session`（脚本未插入 sys.path，需已安装包或 `PYTHONPATH=src`）。输出为相对路径 `docs/harness-v1/V1-06-wiring.json`，须在仓库根运行且目录已存在；无环境变量、无网络、不写 provenance。

## 风险与边界

- `assert` 把事件序号硬编码为 `[4, 5]`（L75）：此前追加的事件条数一变即 AssertionError；`python -O` 下断言被整体跳过，缺口场景会静默退化。
- 全程无 try/except：任一 API 契约变化直接抛栈，不写产物、不留失败记录。
- 相对路径写入不建目录，cwd 不在仓库根时抛 FileNotFoundError。
- 判定依赖字符串前缀 `repair:` 约定，属对 `ProjectionStream.item` 返回值格式的隐式契约。
