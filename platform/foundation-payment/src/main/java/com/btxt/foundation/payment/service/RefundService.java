package com.btxt.foundation.payment.service;

import com.btxt.foundation.common.audit.AuditService;
import com.btxt.foundation.order.domain.Order;
import com.btxt.foundation.order.domain.OrderItem;
import com.btxt.foundation.order.domain.OrderStatus;
import com.btxt.foundation.order.service.OrderExceptions;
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
import org.springframework.dao.DuplicateKeyException;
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
        // 幂等快路径：普通非锁定读，不加任何 pay_refunds 间隙锁。
        Refund existing = refunds.findByUserAndKey(userId, key);
        if (existing != null) {
            return existing;
        }
        orders.getOwned(userId, orderId);
        Payment payment = payments.findSucceededByOrder(orderId);
        if (payment == null) {
            throw new PaymentExceptions.RefundNotAllowedException("未找到已成功的支付单");
        }
        // N1：统一 payment → order → account → lot 锁序。
        // 支付行锁是同一支付单退款的唯一串行化点；与履约（FulfillmentService）串行化。
        Payment lockedPayment = payments.lockById(payment.id());
        if (lockedPayment == null) {
            throw new PaymentExceptions.RefundNotAllowedException("未找到已成功的支付单");
        }
        Order order = orders.lockById(orderId);
        if (order == null || order.userId() != userId) {
            throw new OrderExceptions.OrderNotFoundException("订单不存在");
        }
        if (order.status() != OrderStatus.PAID && order.status() != OrderStatus.FULFILLED) {
            // 支付行锁已串行化同单退款：同键并发时胜出方已提交，当前读返回既有退款行（幂等重放）。
            Refund raced = refunds.findForShareByUserAndKey(userId, key);
            if (raced != null) {
                return raced;
            }
            throw new PaymentExceptions.RefundNotAllowedException("订单状态不允许退款");
        }
        LocalDateTime now = LocalDateTime.now(clock);
        if (order.paidAt() == null || order.paidAt().isBefore(now.minusHours(windowHours))) {
            throw new PaymentExceptions.RefundNotAllowedException("已超过退款窗口");
        }
        boolean wasFulfilled = order.status() == OrderStatus.FULFILLED;
        long totalCreditsIssued = 0;
        if (wasFulfilled) {
            OrderItem item = orders.item(orderId);
            totalCreditsIssued = item.tokenAmount() * order.quantity();
        }
        // 账户先行、lot 在后：与钱包所有扣减路径保持 account → lot 锁序。
        wallet.lockAccount(userId);
        CreditLot lot = wallet.lockLotByOrder(orderId);
        long refundableCredits = lot == null ? 0 : lot.remaining();
        // 已退金额直接读锁定支付行的 refunded_cents（不再 SUM pay_refunds FOR UPDATE，避免间隙锁）。
        long alreadyRefunded = lockedPayment.refundedCents();
        long maxMoneyRefund = lockedPayment.amountCents() - alreadyRefunded;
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
        // 认领：退款行插入先于任何资金副作用（ledger/claw/markRefunded），唯一键冲突即幂等重放。
        try {
            refunds.insert(refundNo, userId, orderId, payment.id(), amount, truncate(reason), key, now);
        } catch (DuplicateKeyException racedKey) {
            Refund winner = refunds.findForShareByUserAndKey(userId, key);
            if (winner != null) {
                return winner;
            }
            throw racedKey;
        }
        long refundId = refunds.lastInsertId();
        // 同一事务内在支付行锁保护下累加已退金额；成功后退款总计不得超过支付金额。
        if (payments.addRefunded(payment.id(), amount, now) == 0) {
            throw new PaymentExceptions.RefundNotAllowedException("超过可退上限");
        }
        wallet.postPaymentRefund(refundNo, orderId, amount, "refund:" + refundNo, now);
        if (wasFulfilled && clawCredits > 0) {
            wallet.refundCreditsFromLot(userId, orderId, refundNo, clawCredits, now);
        }
        if (alreadyRefunded + amount == lockedPayment.amountCents()) {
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
