package com.btxt.foundation.payment.service;

import com.btxt.foundation.common.audit.AuditService;
import com.btxt.foundation.order.domain.Order;
import com.btxt.foundation.order.domain.OrderItem;
import com.btxt.foundation.order.domain.OrderStatus;
import com.btxt.foundation.order.service.OrderService;
import com.btxt.foundation.payment.domain.Payment;
import com.btxt.foundation.payment.domain.Refund;
import com.btxt.foundation.payment.persistence.PaymentMapper;
import com.btxt.foundation.payment.persistence.RefundMapper;
import com.btxt.foundation.wallet.domain.CreditLot;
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
        if (windowHours < 1) {
            throw new IllegalStateException("btxt.payment.refund-window-hours must be >= 1");
        }
        this.refunds = refunds;
        this.payments = payments;
        this.orders = orders;
        this.wallet = wallet;
        this.audit = audit;
        this.clock = clock;
        this.windowHours = windowHours;
    }

    @Transactional
    public Refund refund(long userId, long orderId, Long amountCents, String reason,
                         String idempotencyKey) {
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
        // B2：锁支付行串行化同支付并发退款，sumSucceededByPayment 只读已提交行，
        // 不同 Idempotency-Key 并发时可双重计算 maxMoneyRefund 造成超退。
        payments.lockById(payment.id());
        boolean wasFulfilled = order.status() == OrderStatus.FULFILLED;
        long totalCreditsIssued = 0;
        if (wasFulfilled) {
            OrderItem item = orders.item(orderId);
            totalCreditsIssued = item.tokenAmount() * order.quantity();
        }
        CreditLot lot = wallet.lotByOrder(orderId);
        long refundableCredits = lot == null ? 0 : lot.remaining();
        long maxMoneyRefund = payment.amountCents() - refunds.sumSucceededByPayment(payment.id());
        long creditBound = totalCreditsIssued > 0 && order.amountCents() > 0
                ? refundableCredits * order.amountCents() / totalCreditsIssued
                : maxMoneyRefund;
        long allowedMax = Math.min(maxMoneyRefund, creditBound);
        long amount = amountCents == null ? allowedMax : amountCents;
        if (amount <= 0) {
            throw new PaymentExceptions.RefundNotAllowedException("无可退金额");
        }
        if (amount > allowedMax) {
            throw new PaymentExceptions.RefundNotAllowedException("超过可退上限");
        }
        // B1：claw 用进位——保证每次退款收回 credits 价值 ≥ 退款金额，
        // 且 amount ≤ creditBound 时可证 claw ≤ refundableCredits。
        long clawCredits = totalCreditsIssued > 0
                ? (amount * totalCreditsIssued + order.amountCents() - 1) / order.amountCents()
                : 0;
        String refundNo = "REF-" + UUID.randomUUID();
        refunds.insert(refundNo, userId, orderId, payment.id(), amount, truncate(reason), key, now);
        long refundId = refunds.lastInsertId();
        wallet.postPaymentRefund(refundNo, orderId, amount, "refund:" + refundNo, now);
        if (wasFulfilled && clawCredits > 0) {
            wallet.refundCreditsFromLot(userId, orderId, refundNo, clawCredits, now);
        }
        if (amount == maxMoneyRefund) {
            orders.markRefunded(orderId);
        }
        refunds.markSucceeded(refundId, now);
        audit.append("USER", userId, "ORDER_REFUND", "order", orderId,
                "{\"refundNo\":\"" + refundNo + "\",\"amount_cents\":" + amount
                        + ",\"claw_credits\":" + clawCredits + "}");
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
