# platform/foundation-common/src/main/java/com/btxt/foundation/common/outbox/OutboxWriter.java

- sha256: d0736c6588511dcf4969a1c9a8d499f04ca5092420ccc3fa8609007a01b43f69
- category: code
- loc: 19
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

事务性发件箱的写入门面：把聚合类型/聚合 id/事件类型/载荷 JSON 与时间一起交给 `OutboxMapper` 落库，供异步投递器后续扫描发送。

## 关键实现

- 声明（L6-L7）：`@Service`，字段 `OutboxMapper outbox`。
- 构造（L11-L14）：单一依赖，无配置项。
- `append`（L15-L18）：五个入参原样透传，`outbox.insert(aggregateType, aggregateId, eventType, payloadJson, now)`，本方法不生成 id、不设状态、不加时间。
- 时间由调用方提供（L16 形参 `LocalDateTime now`），写入侧不使用注入的 `Clock`。

## 依赖与契约

依赖 `OutboxMapper.insert`（同包，参数为 `aggregateType, aggregateId, eventType, payloadJson, now`），对应 `OutboxEvent` 读模型中的 `status/attempts/nextAttemptAt` 由数据库默认值或其他语句维护。调用方为 `OrderService`、`PaymentService` 等（均以字段注入方式持有本类）。本类无 `@Transactional`，事务边界由调用方决定。

## 风险与边界

- 时间戳由调用方传入，同一业务事务内不同调用点可能给出不同 `now`，事件排序依赖该值。
- 无事务注解：若不与业务写入处于同一事务，发件箱与业务数据可能不一致，本文件无法保证。
- `payloadJson` 不做 JSON 合法性校验，也无可序列化契约，消费端解析失败只能靠重试耗尽。
- 无去重键：重复调用会写多条事件，幂等责任外置。
