package com.btxt.foundation.wallet.service;

import com.btxt.foundation.wallet.domain.CreditLot;
import com.btxt.foundation.wallet.domain.WalletAccount;
import com.btxt.foundation.wallet.persistence.AccountMapper;
import com.btxt.foundation.wallet.persistence.CreditLotMapper;
import com.btxt.foundation.wallet.persistence.PayLedgerMapper;
import com.btxt.foundation.wallet.persistence.TokenLedgerMapper;
import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class WalletService {

    public static final String PAY_CLEARING = "PAY_CLEARING";
    public static final String SALES_PAYABLE = "SALES_PAYABLE";
    public static final String PLATFORM_ISSUANCE = "PLATFORM_ISSUANCE";
    public static final String USER_CREDIT = "USER_CREDIT";
    public static final String USER_FROZEN = "USER_FROZEN";
    public static final String PLATFORM_REVENUE = "PLATFORM_REVENUE";

    private final AccountMapper accounts;
    private final CreditLotMapper lots;
    private final PayLedgerMapper payLedger;
    private final TokenLedgerMapper tokenLedger;

    public WalletService(AccountMapper accounts, CreditLotMapper lots,
                         PayLedgerMapper payLedger, TokenLedgerMapper tokenLedger) {
        this.accounts = accounts;
        this.lots = lots;
        this.payLedger = payLedger;
        this.tokenLedger = tokenLedger;
    }

    @Transactional
    public WalletAccount ensureAccount(long userId, LocalDateTime now) {
        WalletAccount account = accounts.findByUserId(userId);
        if (account != null) {
            return account;
        }
        try {
            accounts.insert(userId, now);
        } catch (DuplicateKeyException ignored) {
            // concurrent creation; fall through to read
        }
        return accounts.findByUserId(userId);
    }

    public WalletAccount account(long userId) {
        return accounts.findByUserId(userId);
    }

    public List<CreditLot> lots(long userId) {
        return lots.listByUser(userId);
    }

    public CreditLot lotByOrder(long orderId) {
        return lots.findByOrderId(orderId);
    }

    @Transactional
    public void postPaymentSuccess(String orderNo, long orderId, long amountCents,
                                   String idempotencyKey, LocalDateTime now) {
        if (payLedger.countByKey(idempotencyKey) > 0) {
            return;
        }
        postPayTxn("PAYMENT", "order", orderId, idempotencyKey, now,
                PAY_CLEARING, SALES_PAYABLE, amountCents);
    }

    @Transactional
    public void postPaymentRefund(String refundNo, long orderId, long amountCents,
                                  String idempotencyKey, LocalDateTime now) {
        if (payLedger.countByKey(idempotencyKey) > 0) {
            return;
        }
        postPayTxn("REFUND", "order", orderId, idempotencyKey, now,
                SALES_PAYABLE, PAY_CLEARING, amountCents);
    }

    private void postPayTxn(String type, String refType, long refId, String key, LocalDateTime now,
                            String debitCode, String creditCode, long amount) {
        if (amount <= 0) {
            throw new IllegalStateException("ledger amount must be positive");
        }
        payLedger.insertTxn("PT-" + UUID.randomUUID(), type, refType, refId, key, now);
        long txnId = payLedger.lastInsertId();
        payLedger.insertEntry(txnId, debitCode, "D", amount);
        payLedger.insertEntry(txnId, creditCode, "C", amount);
    }

    @Transactional
    public boolean issueOrderCredits(long userId, long orderId, long credits, LocalDateTime now) {
        if (lots.findByOrderId(orderId) != null) {
            return false;
        }
        ensureAccount(userId, now);
        lots.insert(userId, orderId, credits, now);
        postTokenTxn("ISSUE", "order", orderId, "issue:order:" + orderId, now,
                PLATFORM_ISSUANCE, USER_CREDIT, credits, credits);
        if (accounts.addAvailable(userId, credits, now) == 0) {
            throw new IllegalStateException("wallet account missing");
        }
        return true;
    }

    @Transactional
    public long chargeAvailable(long userId, String idempotencyKey, long amount, LocalDateTime now) {
        if (tokenLedger.countByKey(idempotencyKey) > 0) {
            return 0;
        }
        if (amount <= 0) {
            return 0;
        }
        ensureAccount(userId, now);
        WalletAccount account = accounts.findByUserId(userId);
        long charge = Math.min(amount, account.availableCredits());
        if (charge <= 0) {
            return 0;
        }
        if (accounts.consumeAvailable(userId, charge, now) == 0) {
            throw new WalletExceptions.InsufficientCreditsException("可用余额不足");
        }
        consumeLotsFifo(userId, charge, now);
        postTokenTxn("OVERAGE", "reservation", 0, idempotencyKey, now,
                USER_CREDIT, PLATFORM_REVENUE, charge, charge);
        return charge;
    }

    @Transactional
    public void refundCreditsFromLot(long userId, long orderId, String refundNo, long credits,
                                     LocalDateTime now) {
        CreditLot lot = lots.findByOrderId(orderId);
        if (lot == null) {
            throw new WalletExceptions.RefundLotUsedException("订单没有 credit lot");
        }
        if (credits <= 0 || credits > lot.remaining()) {
            throw new WalletExceptions.RefundLotUsedException("退款 credits 超过 lot 未消耗且未退余额");
        }
        ensureAccount(userId, now);
        postTokenTxn("REFUND", "order", orderId, "refundcredits:" + refundNo, now,
                USER_CREDIT, PLATFORM_ISSUANCE, credits, credits);
        if (accounts.subtractAvailable(userId, credits, now) == 0) {
            throw new WalletExceptions.RefundInsufficientAvailableException("可用余额不足，无法扣回未消耗 credits");
        }
        if (lots.addRefunded(lot.id(), credits, now) == 0) {
            throw new WalletExceptions.RefundLotUsedException("lot 未退余额不足");
        }
    }

    @Transactional
    public WalletAccount freezeForReservation(long userId, String reservationNo, long amount,
                                             LocalDateTime now) {
        if (tokenLedger.countByKey("freeze:" + reservationNo) > 0) {
            return accounts.findByUserId(userId);
        }
        ensureAccount(userId, now);
        if (accounts.freeze(userId, amount, now) == 0) {
            throw new WalletExceptions.InsufficientCreditsException("可用 credits 不足");
        }
        postTokenTxn("FREEZE", "reservation", 0, "freeze:" + reservationNo, now,
                USER_CREDIT, USER_FROZEN, amount, amount);
        return accounts.findByUserId(userId);
    }

    @Transactional
    public void settleReservation(long userId, String reservationNo, long reserved, long actual,
                                  LocalDateTime now) {
        if (tokenLedger.countByKey("settle:" + reservationNo) > 0) {
            return;
        }
        if (actual < 0 || actual > reserved) {
            throw new IllegalArgumentException("actual credits must be within [0, reserved]");
        }
        if (actual > 0 && accounts.consumeFrozen(userId, actual, now) == 0) {
            throw new WalletExceptions.InsufficientCreditsException("冻结余额不足");
        }
        if (actual > 0) {
            consumeLotsFifo(userId, actual, now);
        }
        long released = reserved - actual;
        if (released > 0 && accounts.releaseToAvailable(userId, released, now) == 0) {
            throw new WalletExceptions.InsufficientCreditsException("冻结余额不足");
        }
        tokenLedger.insertTxn("TT-" + UUID.randomUUID(), "SETTLE", "reservation", 0,
                "settle:" + reservationNo, now);
        long txnId = tokenLedger.lastInsertId();
        tokenLedger.insertEntry(txnId, USER_FROZEN, "D", reserved);
        if (actual > 0) {
            tokenLedger.insertEntry(txnId, PLATFORM_REVENUE, "C", actual);
        }
        if (released > 0) {
            tokenLedger.insertEntry(txnId, USER_CREDIT, "C", released);
        }
    }

    @Transactional
    public void releaseReservation(long userId, String reservationNo, long amount, LocalDateTime now) {
        if (tokenLedger.countByKey("release:" + reservationNo) > 0) {
            return;
        }
        if (accounts.releaseToAvailable(userId, amount, now) == 0) {
            throw new WalletExceptions.InsufficientCreditsException("冻结余额不足");
        }
        postTokenTxn("RELEASE", "reservation", 0, "release:" + reservationNo, now,
                USER_FROZEN, USER_CREDIT, amount, amount);
    }

    @Transactional
    public boolean postpaidCharge(long userId, String jobKey, long actual, LocalDateTime now) {
        if (actual <= 0) {
            return true;
        }
        if (tokenLedger.countByKey("postpaid:" + jobKey) > 0) {
            return true;
        }
        if (accounts.consumeAvailable(userId, actual, now) == 0) {
            return false;
        }
        consumeLotsFifo(userId, actual, now);
        postTokenTxn("POSTPAID", "job", 0, "postpaid:" + jobKey, now,
                USER_CREDIT, PLATFORM_REVENUE, actual, actual);
        return true;
    }

    private void consumeLotsFifo(long userId, long amount, LocalDateTime now) {
        long remaining = amount;
        for (com.btxt.foundation.wallet.domain.CreditLot lot : lots.listConsumable(userId)) {
            if (remaining <= 0) {
                return;
            }
            long take = Math.min(remaining, lot.remaining());
            if (lots.consume(lot.id(), take, now) == 0) {
                throw new IllegalStateException("credit lot changed concurrently");
            }
            remaining -= take;
        }
        if (remaining > 0) {
            throw new IllegalStateException("credit lots do not cover consumed credits");
        }
    }

    private void postTokenTxn(String type, String refType, long refId, String key, LocalDateTime now,
                              String debitCode, String creditCode, long debit, long credit) {
        if (debit != credit) {
            throw new IllegalStateException("token txn unbalanced");
        }
        tokenLedger.insertTxn("TT-" + UUID.randomUUID(), type, refType, refId, key, now);
        long txnId = tokenLedger.lastInsertId();
        tokenLedger.insertEntry(txnId, debitCode, "D", debit);
        if (credit > 0) {
            tokenLedger.insertEntry(txnId, creditCode, "C", credit);
        }
    }
}
