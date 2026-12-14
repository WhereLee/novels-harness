# web/tsconfig.json

- sha256: 770b4140bbb581e2dfd9ea9946ffc9c75a1d86ba7d2db5f77c83e37cbdf9d808
- category: config
- loc: 7
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

TypeScript 解决方案配置：自身不编译任何文件，只把浏览器侧与 Node 侧两个子工程组合起来，供 `tsc -b` 统一增量构建。

## 关键实现

- `files: []`（L2）：本层不持有根文件，避免重复编译。
- `references`（L3-L6）：分别指向 `./tsconfig.app.json` 与 `./tsconfig.node.json`，构成 project references。
- 无 `compilerOptions`、无 `include`，所有规则都下沉到子配置。

## 依赖与契约

`web/package.json` 的 `build` 脚本执行 `tsc -b`（package.json L8），解析入口即本文件；两个被引用配置各自写 `tsBuildInfoFile` 到 `node_modules/.tmp/`，因此解决方案构建是增量的。Vite 打包阶段不读取本文件，转译由 esbuild 独立完成。

## 风险与边界

- `files` 与 `include` 均为空，若新增源码目录必须在 `tsconfig.app.json` 的 `include` 中覆盖，否则不会被类型检查。
- 解决方案构建依赖 `node_modules` 可写（`.tmp` 下的 tsbuildinfo），在只读依赖目录环境下会失败。
- 未发现其他显式风险。
