# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/domain/UploadStatus.java

- sha256: 993ecb6169eff7620434c0d66bfebb45dd87b7e0a9475e3f298e9a973b65003d
- category: code
- loc: 8
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

上传记录状态枚举：定义 `STORED`、`IMPORTING`、`IMPORTED`、`FAILED` 四个常量，作为 `Upload.status` 的取值集合，并隐含"已落存储 → 导入中 → 导入完成/失败"的阶段划分。

## 关键实现

- 枚举声明（L3）：`public enum UploadStatus`，包 `com.btxt.foundation.catalog.domain`（L1）。
- 常量（L4-L7）：`STORED`（文件已存储）、`IMPORTING`（导入中）、`IMPORTED`（导入完成）、`FAILED`（失败），逐行声明、无注释。
- 无字段、无方法、无注解：取值语义只由常量名表达，无显式编码或显示文案。

## 依赖与契约

无 import。被 `Upload` 记录（L12）作为 `status` 字段类型引用，对应列 `cat_uploads.status`；`UploadMapper.insert` 以 `String` 形参接收状态，故枚举名必须与库中字符串完全一致。`IMPORTED` 与书目侧 `BookStatus.READY` 的阶段衔接由解析流程决定，但两者是独立枚举，不存在编译期关联。

## 风险与边界

- 四个状态未划分"上传完成"与"导入排队"之间的中间态，`STORED` 承担了含义模糊的初始态。
- 状态迁移合法性未声明，可任意从 `IMPORTED` 回到 `STORED` 而不被本类型阻止。
- 与 `BookStatus` 语义重叠（导入/就绪），映射关系散落在服务层，容易出现两套不一致的判定。
- 未发现显式安全风险。
