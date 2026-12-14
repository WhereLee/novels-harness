# scripts/v1_11a_recovery.py

- sha256: a6238c4f3b093011e97d9259bd318274b14ef31591836ebea5f878de9f5adc31
- category: code
- loc: 413
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-11a 恢复矩阵：三个探针分别验证崩溃后冷读、重启与墓碑、以及多标签页 mux 一致性。每个探针在 `tempfile.mkdtemp` 建独立库根，避免触碰产品数据；多标签探针用真实 `/api/remote.mux` 两个已 accept 客户端断言同一提交收到相同 seq 与 patch。结果写 `docs/harness-v1/V1-11a-recovery.json`，全部 check 为真才退出 0。

## 关键实现

- 夹具（L34-L81）：`StubLibrary` 只暴露单个 `BookRecord`；`make_harness` 建 `ProductionHarness` 并 `bootstrap()`；`append_turn` 追加 `turn/start`+`user/message`+`assistant/message`，可选 `turn/end` 后 `flush()`。
- `probe_crash`（L84-L144）：写入未闭合回合后关闭 harness，直接读磁盘断言无 `turn/end`（L97-L104）；重启后要求 journal 仅 1 条且末条 `status == "interrupted"`（L107-L116）、列表中 `status=interrupted` 且 `active_turn==0`（L117-L125）、且冷读前后磁盘字节完全一致（L126-L138）。
- `probe_restart_tombstone`（L147-L211）：建两个会话并各写一轮，删除其一后断言 `<session>.deleted` 存在（L163-L166）；重启后列表行与删除前一致且不含被删会话、保留会话 journal 条数不变、对被删会话 `journal_entries` 抛 `KeyError`、墓碑文件仍在（L169-L205）。
- `probe_multi_tab`（L214-L373）：写一条 `user/message` 与一条 `ask/request` 后 `_register_read`；用 `create_app(harness.service)` + `TestClient` 开 A/B/C 三个 websocket，A/B 各发 `open` 并 `accept`，断言两者快照 `pendingAsk` 相同且等于"你想聊谁？"（L270-L280）。
- 一致性断言（L306-L341）：`clear_pending_asks` 返回 1；A/B 各收到一个 `item` 帧且 `seq` 相等、patch 键值序列相同、`pendingAsk` 补丁值为 None；最终 `service.snapshot` 的 `pendingAsk` 为 None。
- 未授权流（L282-L367）：C 只发 `open` 不 accept，另起守护线程读帧，主线等待 0.6 秒后断言 C 未收到任何帧（L360-L367）；快照 transcript 两侧相等且恰好 1 条消息。
- `main`（L376-L409）：逐个执行三探针，把 `(check, ok, detail)` 三元组归一为对象，`probe_ok` 要求全部为真且非空，`ok_all` 汇总后写产物并以退出码表达。

## 依赖与契约

依赖 `fastapi.testclient.TestClient`、`bookfriend.harness.api.fastapi.create_app`、`bookfriend.app.runtime.ProductionHarness`、`bookfriend.library.BookRecord` 与 `evidence_provenance.provenance`（L24-L29）；`sys.path` 同时插入 `<root>/src` 与 `<root>/scripts`（L21-L22）。无命令行参数、不读环境变量。仅写 `docs/harness-v1/V1-11a-recovery.json`，其余读写均在临时目录内并在 `finally` 删除。

## 风险与边界

- 依赖私有接口 `harness._register_read`（L236）与 `harness._tombstone_path`（L163），内部重构会直接破坏探针。
- 探针内部异常被捕获并折叠为一条 failed check（L140-L141、L207-L208、L369-L370），产物只保留 traceback 文本，没有失败分类。
- "未授权流收不到帧"以 `reader.join(timeout=0.6)` 的时间窗判定（L360-L367），属时序假设，慢机上可能漏判。
- 多标签断言绑定具体投影名 `pendingAsk`/`transcript`（L270、L342-L359）与中文提问文本，投影重命名后需同步修改。
