# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/service/CatalogExceptions.java

- sha256: 29d918e583734c22fbba377196b064dcb53c24c66fd9182a43c9496d87c616a9
- category: code
- loc: 37
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

目录（书籍/商品/上传/会话归属）域的业务异常容器：静态嵌套类集中声明 5 种失败场景，供服务层抛出，由 Web 层统一翻译。

## 关键实现

- 容器（L3-L6）：`final` 类 + 私有构造，仅作命名空间。
- `BookNotFoundException`（L8-L12）：无参，固定文案"书不存在"。
- `InvalidUploadException`（L14-L18）：携带 message，用于上传参数/内容不合法。
- `UploadTooLargeException`（L20-L24）：无参，固定文案"文件超过 80MB 上限"。
- `ProductConflictException`（L26-L30）：携带 message，用于商品并发/唯一性冲突。
- `SessionOwnerConflictException`（L32-L36）：无参，固定文案"会话归属已存在"。

## 依赖与契约

仅依赖 JDK，无 import。被 `CatalogService` 等抛出；在 `core.web.ApiExceptionHandler` 中对应书不存在→404、上传不合法→400、文件过大→413、商品冲突/会话冲突→409。`80MB` 上限以文案形式出现在异常消息中，真实阈值由上传校验逻辑决定，两者需人工保持一致。

## 风险与边界

- 上限值（80MB）写在异常消息常量里，若校验阈值变更而文案未改，对外提示将与实际行为不一致。
- 异常无错误码字段与目标标识，响应中的具体对象需依赖处理器附加 detail。
- 全部为 `RuntimeException`，未映射的类型会落到 500 而非 4xx。
- 未发现显式风险（除上述文案与阈值脱钩隐患）。
