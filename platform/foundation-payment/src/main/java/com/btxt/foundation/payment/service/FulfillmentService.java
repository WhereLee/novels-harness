package com.btxt.foundation.payment.service;

import com.btxt.foundation.common.audit.AuditService;
import com.btxt.foundation.common.outbox.OutboxEvent;
import com.btxt.foundation.common.outbox.OutboxMapper;
import com.btxt.foundation.order.domain.Order;
import com.btxt.foundation.order.domain.OrderItem;
import com.btxt.foundation.order.domain.OrderStatus;
import com.btxt.foundation.order.service.OrderService;
import com.btxt.foundation.payment.domain.Payment;
import com.btxt.foundation.payment.persistence.PaymentMapper;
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
    private final AuditService audit;
    private final PaymentMapper payments;

    public FulfillmentService(OutboxMapper outbox, OrderService orders, WalletService wallet,
                              PlatformTransactionManager transactionManager, MeterRegistry metrics,
                              Clock clock, AuditService audit, PaymentMapper payments) {
        this.outbox = outbox;
        this.orders = orders;
        this.wallet = wallet;
        this.transaction = new TransactionTemplate(transactionManager);
        this.metrics = metrics;
        this.clock = clock;
        this.audit = audit;
        this.payments = payments;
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
        LocalDateTime now = LocalDateTime.now(clock);
        Order snapshot = orders.get(event.aggregateId());
        if (snapshot == null) {
            skip(event, "MISSING");
            outbox.markPublished(event.id(), now);
            return;
        }
        if (snapshot.status() != OrderStatus.PAID) {
            skip(event, snapshot.status().name());
            outbox.markPublished(event.id(), now);
            return;
        }
        Payment payment = payments.findSucceededByOrder(snapshot.id());
        if (payment == null) {
            skip(event, "NO_PAYMENT");
            outbox.markPublished(event.id(), now);
            return;
        }
        // N1：与退款统一 payment → order 锁序；锁后以锁定读获取最新已提交订单/支付状态，
        // 消除"履约已提交 × 退款陈旧快照"窗口。认领式交付（B3）保持不变。
        Payment lockedPayment = payments.lockById(payment.id());
        Order order = orders.lockById(snapshot.id());
        if (order == null || order.status() != OrderStatus.PAID) {
            skip(event, order == null ? "MISSING" : order.status().name());
        } else if (lockedPayment != null && lockedPayment.refundedCents() > 0) {
            // B3：退款已发生（部分退款未退清）时取消交付——先退钱再发全量 credits 会让用户
            // 净赚退款等值 credits；余额部分仍可继续退，事件照常发布不重试。
            skip(event, "REFUND_STARTED");
        } else if (!orders.markFulfilled(order.id())) {
            // B3：条件认领失败 = 并发方已迁移状态（退款/关闭），本次不发放。
            skip(event, "CLAIM_LOST");
        } else {
            OrderItem item = orders.item(order.id());
            long credits = item.tokenAmount() * order.quantity();
            wallet.issueOrderCredits(order.userId(), order.id(), credits, now);
            metrics.counter("order_fulfilled_total").increment();
        }
        outbox.markPublished(event.id(), now);
    }

    private void skip(OutboxEvent event, String reason) {
        metrics.counter("fulfillment_skipped_total").increment();
        log.warn("fulfillment skipped: orderId={} reason={}", event.aggregateId(), reason);
        // V2-D09 条款 6-1：跳过必须留审计痕迹；与 markPublished 同事务，重试不产生重复。
        audit.append("SYSTEM", 0, "FULFILLMENT_SKIPPED", "order", event.aggregateId(),
                "{\"reason\":\"" + reason + "\"}");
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
