package com.btxt.foundation.common.outbox;

import java.time.LocalDateTime;

public record OutboxEvent(
        long id,
        String aggregateType,
        long aggregateId,
        String eventType,
        String payloadJson,
        String status,
        int attempts,
        LocalDateTime nextAttemptAt) {
}
