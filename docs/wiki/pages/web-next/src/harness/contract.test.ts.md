# web-next/src/harness/contract.test.ts
- sha256: 15747b4963351d1785f84bdba959ccd3fc4789f03b9d5c0e65dad51142a47419
- category: code
- loc: 172
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
以协议夹具 `docs/harness-v1/V1-06-contract.json` 为唯一真源，校验客户端常量、帧编解码与投影存储行为与契约一致，并验证越界帧被拒绝。

## 关键实现
- 夹具载入（L2-L25）：直接 import JSON 并以 `Fixture` 断言类型，含 `contractVersion`、`projections`、`frames.client/server`、`errors`。
- 常量一致性（L28-L36）：`projections` 的键集合与 `BASE_PROJECTION_KEYS` 相等；`PROJECTION_KEYS` 等于基础与扩展键的并集；`errors` 与 `ERROR_CODES` 排序后相等。
- 服务端帧解码（L38-L53）：断言四个帧类型依次为 `open/item/end/error`；`open.generation === 1`、`open.seq === 4`、transcript `stateVersion === 2`；item 的 `seq === 5` 且首个 patch `key === "transcript"`。
- 客户端帧往返（L55-L60）：对每个 client 帧执行 `encodeClientFrame` 后 `JSON.parse`，必须与原对象深相等。
- 存储应用（L62-L80）：`proposeBaseline` + `acceptBaseline` 后 `status === "live"`、`cursor === 4`、transcript 含 2 条；应用 item 后返回 `"applied"`、`cursor === 5`、transcript 消息数为 0（夹具补丁为清空操作）。
- 越界拒绝（L82-L125）：未知 projection 键、patch 缺 `value`、未知 error code、负 `generation` 四种情况分别抛 `ProtocolViolation` 或匹配错误消息。
- 形状校验（L128-L172）：另建 store 应用 `transcript.v2` 全形补丁，断言结果为 `"applied"` 且消息数增至 2。

## 依赖与契约
- 依赖 `./contract` 的 `BASE_PROJECTION_KEYS/EXTENSION_PROJECTION_KEYS/PROJECTION_KEYS/ERROR_CODES/ProtocolViolation/decodeServerFrame/encodeClientFrame` 与 `./store` 的 `ProjectionStore`。
- 夹具路径位于 `docs/` 下，靠 `tsconfig.json` 的 `resolveJsonModule` 解析；`docs/` 本身不在前端 `include` 中，但作为 import 目标可被读取。
- 断言把「投影键、错误码、帧线格式」固化为跨端契约：任一侧改动都会在此失败。

## 风险与边界
- 强绑定夹具具体数值（seq 4/5、stateVersion 2、消息数 2/0），夹具更新需同步修改测试。
- 依赖 `docs/` 目录随源码树发布；若前端独立打包或裁剪 docs，本测试无法运行。
- 只验证解码与存储，不验证真实网络传输（WebSocket 分帧、重连）行为。
