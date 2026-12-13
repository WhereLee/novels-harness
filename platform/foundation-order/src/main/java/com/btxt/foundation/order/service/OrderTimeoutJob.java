package com.btxt.foundation.order.service;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
public class OrderTimeoutJob {

    private static final Logger log = LoggerFactory.getLogger(OrderTimeoutJob.class);

    private final OrderService orders;
    private final int timeoutMinutes;

    public OrderTimeoutJob(OrderService orders,
                           @Value("${btxt.order.timeout-minutes:15}") int timeoutMinutes) {
        this.orders = orders;
        this.timeoutMinutes = timeoutMinutes;
    }

    @Scheduled(fixedDelayString = "${btxt.order.timeout-poll-ms:60000}")
    public void poll() {
        try {
            int closed = orders.closeExpired(timeoutMinutes, 100);
            if (closed > 0) {
                log.info("closed {} expired orders", closed);
            }
        } catch (RuntimeException error) {
            log.warn("order timeout scan failed", error);
        }
    }
}
