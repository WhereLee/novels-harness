-- G1 B 组 blocker（B-B1/B-B2）：以支付行作为退款唯一串行化点，取消 pay_refunds 范围的加锁读。
-- 已退金额维护在 pay_payments.refunded_cents，仅在退款成功时于同一事务内累加。

ALTER TABLE pay_payments ADD COLUMN refunded_cents BIGINT NOT NULL DEFAULT 0 AFTER amount_cents;

UPDATE pay_payments
SET refunded_cents = COALESCE((
    SELECT SUM(r.amount_cents) FROM pay_refunds r
    WHERE r.payment_id = pay_payments.id AND r.status = 'SUCCEEDED'
), 0);
