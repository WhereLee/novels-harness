package com.btxt.foundation.payment.service;

import com.btxt.foundation.common.audit.AuditService;
import com.btxt.foundation.order.domain.Order;
import com.btxt.foundation.order.domain.OrderStatus;
import com.btxt.foundation.order.service.OrderService;
import com.btxt.foundation.payment.domain.Payment;
import com.btxt.foundation.payment.domain.Refund;
import com.btxt.foundation.payment.persistence.PaymentMapper;
import com.btxt.foundation.payment.persistence.RefundMapper;
import com.btxt.foundation.wallet.service.WalletService;
import java.time.Clock;
import java.time.LocalDateTime;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class RefundService {

    private final RefundMapper refunds;
    private final PaymentMapper payments;
    private final OrderService orders;
    private final WalletService wallet;
    private final AuditService audit;
    private final Clock clock;
    private final int windowHours;

    public RefundService(RefundMapper refunds, PaymentMapper payments, OrderService orders,
                         WalletService wallet, AuditService audit, Clock clock,
                         @Value("${btxt.payment.refund-window-hours:168}") int windowHours) {
        this.refunds = refunds;
        this.payments = payments;
        this.orders = orders;
        this.wallet = wallet;
        this.audit = audit;
        this.clock = clock;
        this.windowHours = windowHours;
    }

    @Transactional
    public Refund refund(long userId, long orderId, String reason, String idempotencyKey) {
        String key = requireKey(idempotencyKey);
        Refund existing = refunds.findByUserAndKey(userId, key);
        if (existing != null) {
            return existing;
        }
        Order order = orders.getOwned(userId, orderId);
        if (order.status() != OrderStatus.PAID && order.status() != OrderStatus.FULFILLED) {
            throw new PaymentExceptions.RefundNotAllowedException("订单状态不允许退款");
        }
        LocalDateTime now = LocalDateTime.now(clock);
        if (order.paidAt() == null || order.paidAt().isBefore(now.minusHours(windowHours))) {
            throw new PaymentExceptions.RefundNotAllowedException("已超过退款窗口");
        }
        Payment payment = payments.findSucceededByOrder(orderId);
        if (payment == null) {
            throw new PaymentExceptions.RefundNotAllowedException("未找到已成功的支付单");
        }
        Refund already = refunds.findByPayment(payment.id());
        if (already != null) {
            return already;
        }
        boolean wasFulfilled = order.status() == OrderStatus.FULFILLED;
        String refundNo = "REF-" + UUID.randomUUID();
        refunds.insert(refundNo, userId, orderId, payment.id(), order.amountCents(),
                truncate(reason), key, now);
        long refundId = refunds.lastInsertId();
        orders.markRefunded(orderId);
        wallet.postPaymentRefund(refundNo, orderId, order.amountCents(),
                "refund:" + refundNo, now);
        if (wasFulfilled) {
            wallet.refundOrderCredits(userId, orderId, now);
        }
        refunds.markSucceeded(refundId, now);
        audit.append("USER", userId, "ORDER_REFUND", "order", orderId,
                "{\"refundNo\":\"" + refundNo + "\"}");
        return refunds.findByUserAndKey(userId, key);
    }

    private static String requireKey(String key) {
        if (key == null || key.isBlank() || key.length() > 64) {
            throw new PaymentExceptions.RefundNotAllowedException("缺少或非法的 Idempotency-Key");
        }
        return key.trim();
    }

    private static String truncate(String reason) {
        if (reason == null) {
            return null;
        }
        return reason.length() > 500 ? reason.substring(0, 500) : reason;
    }
}
