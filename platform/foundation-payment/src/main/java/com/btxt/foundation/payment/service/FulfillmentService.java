package com.btxt.foundation.payment.service;

import com.btxt.foundation.common.outbox.OutboxEvent;
import com.btxt.foundation.common.outbox.OutboxMapper;
import com.btxt.foundation.order.domain.Order;
import com.btxt.foundation.order.domain.OrderItem;
import com.btxt.foundation.order.domain.OrderStatus;
import com.btxt.foundation.order.service.OrderService;
import com.btxt.foundation.wallet.service.WalletService;
import io.micrometer.core.instrument.MeterRegistry;
import java.time.Clock;
import java.time.LocalDateTime;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class FulfillmentService {

    private static final Logger log = LoggerFactory.getLogger(FulfillmentService.class);
    private static final int MAX_ATTEMPTS = 10;

    private final OutboxMapper outbox;
    private final OrderService orders;
    private final WalletService wallet;
    private final TransactionTemplate transaction;
    private final MeterRegistry metrics;
    private final Clock clock;

    public FulfillmentService(OutboxMapper outbox, OrderService orders, WalletService wallet,
                              PlatformTransactionManager transactionManager, MeterRegistry metrics,
                              Clock clock) {
        this.outbox = outbox;
        this.orders = orders;
        this.wallet = wallet;
        this.transaction = new TransactionTemplate(transactionManager);
        this.metrics = metrics;
        this.clock = clock;
    }

    @Scheduled(fixedDelayString = "${btxt.outbox.poll-ms:2000}")
    public void poll() {
        try {
            runOnce();
        } catch (RuntimeException error) {
            log.warn("outbox poll failed", error);
        }
    }

    public int runOnce() {
        LocalDateTime now = LocalDateTime.now(clock);
        List<OutboxEvent> due = outbox.findDueByType("order.paid", now, 100);
        int processed = 0;
        for (OutboxEvent event : due) {
            try {
                transaction.executeWithoutResult(status -> apply(event));
                processed++;
            } catch (RuntimeException error) {
                recordFailure(event, error);
            }
        }
        return processed;
    }

    private void apply(OutboxEvent event) {
        Order order = orders.get(event.aggregateId());
        LocalDateTime now = LocalDateTime.now(clock);
        if (order != null && order.status() == OrderStatus.PAID) {
            OrderItem item = orders.item(order.id());
            long credits = item.tokenAmount() * order.quantity();
            wallet.issueOrderCredits(order.userId(), order.id(), credits, now);
            orders.markFulfilled(order.id());
            metrics.counter("order_fulfilled_total").increment();
        }
        outbox.markPublished(event.id(), now);
    }

    private void recordFailure(OutboxEvent event, RuntimeException error) {
        LocalDateTime now = LocalDateTime.now(clock);
        String message = error.getMessage() == null ? error.getClass().getSimpleName() : error.getMessage();
        if (message.length() > 500) {
            message = message.substring(0, 500);
        }
        if (event.attempts() + 1 >= MAX_ATTEMPTS) {
            outbox.markDead(event.id(), message);
            metrics.counter("outbox_dead_total").increment();
            log.error("outbox event dead id={} type={}", event.id(), event.eventType());
        } else {
            long delaySeconds = Math.min(300, 1L << Math.min(event.attempts() + 1, 9));
            outbox.markRetry(event.id(), now.plusSeconds(delaySeconds), message);
        }
    }
}
