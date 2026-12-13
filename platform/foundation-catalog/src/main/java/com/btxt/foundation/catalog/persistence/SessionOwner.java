package com.btxt.foundation.catalog.persistence;

import java.time.LocalDateTime;

public record SessionOwner(String sessionId, long bookId, long userId, LocalDateTime createdAt) {
}
