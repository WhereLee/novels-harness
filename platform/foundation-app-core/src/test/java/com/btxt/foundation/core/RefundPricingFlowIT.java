package com.btxt.foundation.core;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.btxt.foundation.account.persistence.UserMapper;
import com.btxt.foundation.catalog.domain.Product;
import com.btxt.foundation.catalog.service.ProductService;
import com.btxt.foundation.common.audit.AuditMapper;
import com.btxt.foundation.common.outbox.OutboxMapper;
import com.btxt.foundation.common.outbox.OutboxWriter;
import com.btxt.foundation.flashsale.domain.Activity;
import com.btxt.foundation.flashsale.service.FlashSaleExceptions;
import com.btxt.foundation.flashsale.service.FlashSaleService;
import com.btxt.foundation.order.domain.Order;
import com.btxt.foundation.order.domain.OrderStatus;
import com.btxt.foundation.order.service.OrderService;
import com.btxt.foundation.payment.domain.Refund;
import com.btxt.foundation.payment.domain.RefundStatus;
import com.btxt.foundation.payment.persistence.RefundMapper;
import com.btxt.foundation.payment.service.FulfillmentService;
import com.btxt.foundation.payment.service.PaymentExceptions;
import com.btxt.foundation.payment.service.PaymentService;
import com.btxt.foundation.payment.service.RefundService;
import com.btxt.foundation.quota.service.QuotaService;
import com.btxt.foundation.wallet.domain.CreditLot;
import com.btxt.foundation.wallet.persistence.PayLedgerMapper;
import com.btxt.foundation.wallet.persistence.TokenLedgerMapper;
import com.btxt.foundation.wallet.service.WalletService;
import com.jayway.jsonpath.JsonPath;
import io.micrometer.core.instrument.MeterRegistry;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.LocalDateTime;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.mysql.MySQLContainer;

/**
 * V2-D09 行为级负控制：软预付 overage 结算、按模型定价、部分退款、限额快照、
 * 非 PAID 订单的 order.paid 事件跳过。
 */
@SpringBootTest
@AutoConfigureMockMvc
@Testcontainers
class RefundPricingFlowIT {

    static final Path UPLOAD_DIR;

    static {
        try {
            UPLOAD_DIR = Files.createTempDirectory("btxt-uploads-");
        } catch (IOException error) {
            throw new ExceptionInInitializerError(error);
        }
    }

    @Container
    static final MySQLContainer MYSQL = new MySQLContainer("mysql:8.4.13");

    @DynamicPropertySource
    static void properties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", MYSQL::getJdbcUrl);
        registry.add("spring.datasource.username", MYSQL::getUsername);
        registry.add("spring.datasource.password", MYSQL::getPassword);
        registry.add("btxt.uploads.dir", UPLOAD_DIR::toString);
    }

    @Autowired
    private org.springframework.test.web.servlet.MockMvc mvc;

    @Autowired
    private UserMapper users;

    @Autowired
    private ProductService products;

    @Autowired
    private OrderService orders;

    @Autowired
    private PaymentService payments;

    @Autowired
    private RefundService refunds;

    @Autowired
    private RefundMapper refundMapper;

    @Autowired
    private FulfillmentService fulfillment;

    @Autowired
    private WalletService wallet;

    @Autowired
    private QuotaService quota;

    @Autowired
    private FlashSaleService flashSales;

    @Autowired
    private OutboxMapper outbox;

    @Autowired
    private OutboxWriter outboxWriter;

    @Autowired
    private MeterRegistry meterRegistry;

    @Autowired
    private PayLedgerMapper payLedger;

    @Autowired
    private TokenLedgerMapper tokenLedger;

    @Autowired
    private JdbcTemplate jdbc;

    @Autowired
    private Clock clock;

    @Autowired
    private AuditMapper audits;

    private static final java.util.concurrent.atomic.AtomicLong LOT_SEQ =
            new java.util.concurrent.atomic.AtomicLong(910000);

    @Test
    void settleChargesOverageUpToActualWhenBalanceSufficient() {
        long uid = uid("ov1");
        wallet.issueOrderCredits(uid, LOT_SEQ.incrementAndGet(), 1000, LocalDateTime.now(clock));

        var reservation = quota.reserve(uid, "s-ov1", "m-1", "chat", 0,
                null, null, 1000, 1000);
        assertEquals(5, reservation.reservedCredits());

        var settled = quota.settle(uid,
                usage(reservation.reservationNo(), 10000, 1000, null, null));
        assertEquals("SETTLED", settled.status());
        assertEquals(12, settled.actualCredits());
        assertEquals(0, settled.unbilledCredits());
        assertEquals(988, wallet.account(uid).availableCredits());
        assertEquals(0, wallet.account(uid).frozenCredits());
        assertEquals(12, wallet.lots(uid).get(0).consumedCredits());

        var again = quota.settle(uid,
                usage(reservation.reservationNo(), 10000, 1000, null, null));
        assertEquals("SETTLED", again.status());
        assertEquals(12, again.actualCredits());
        assertEquals(0, again.unbilledCredits());
        assertEquals(988, wallet.account(uid).availableCredits());
        assertEquals(12, wallet.lots(uid).get(0).consumedCredits());
        assertEquals(0L, tokenLedger.imbalance());
    }

    @Test
    void settleStopsAtZeroBalanceAndRecordsUnbilled() {
        long uid = uid("ov2");
        wallet.issueOrderCredits(uid, LOT_SEQ.incrementAndGet(), 3, LocalDateTime.now(clock));

        var reservation = quota.reserve(uid, "s-ov2", "m-1", "chat", 2);
        assertEquals(2, reservation.reservedCredits());

        var settled = quota.settle(uid,
                usage(reservation.reservationNo(), 30000, 15000, null, null));
        assertEquals(3, settled.actualCredits());
        assertEquals(57, settled.unbilledCredits());
        assertEquals(0, wallet.account(uid).availableCredits());
        assertEquals(0, wallet.account(uid).frozenCredits());
        var record = quota.get(reservation.reservationNo());
        assertEquals(3, record.actualCredits());
        assertEquals(57, record.unbilledCredits());
        assertEquals(0L, tokenLedger.imbalance());
    }

    @Test
    void pricingUsesModelRuleFallsBackToDefaultAndExcludesFuture() {
        long uid = uid("pr1");
        wallet.issueOrderCredits(uid, LOT_SEQ.incrementAndGet(), 1000, LocalDateTime.now(clock));
        insertRule("mimo", "t-mimo", 10, 0, 0, 0, "2026-01-01 00:00:00");
        insertRule("mimo", "t-future", 50, 0, 0, 0, "2030-01-01 00:00:00");

        var hit = quota.reserve(uid, "s-pr1", "m-1", "chat", 0, "mimo", "t-mimo", 1000, 0);
        assertEquals(10, hit.reservedCredits());
        var settledHit = quota.settle(uid, usage(hit.reservationNo(), 2000, 0, "mimo", "t-mimo"));
        assertEquals(20, settledHit.actualCredits());

        var future = quota.reserve(uid, "s-pr1", "m-2", "chat", 0, "mimo", "t-future", 1000, 0);
        assertEquals(1, future.reservedCredits());
        var settledFuture = quota.settle(uid, usage(future.reservationNo(), 2000, 0, "mimo", "t-future"));
        assertEquals(2, settledFuture.actualCredits());

        var fallback = quota.reserve(uid, "s-pr1", "m-3", "chat", 0, "nope", "nope-model", 2000, 0);
        assertEquals(2, fallback.reservedCredits());
    }

    @Test
    void reserveEstimatesFromTokensAndClampsToReserveMax() {
        long uid = uid("cl1");
        wallet.issueOrderCredits(uid, LOT_SEQ.incrementAndGet(), 20000, LocalDateTime.now(clock));

        var huge = quota.reserve(uid, "s-cl1", "m-1", "chat", 0,
                null, null, 10_000_000, 10_000_000);
        assertEquals(2000, huge.reservedCredits());
        quota.release(huge.reservationNo());

        var legacy = quota.reserve(uid, "s-cl1", "m-2", "chat", 100);
        assertEquals(100, legacy.reservedCredits());
        quota.release(legacy.reservationNo());

        var fallback = quota.reserve(uid, "s-cl1", "m-3", "chat", 0);
        assertEquals(500, fallback.reservedCredits());
    }

    @Test
    void partialRefundBoundsByUnconsumedCredits() {
        long uid = uid("rf1");
        Product pack = products.create("rp-pack1", "退款包A", 100, 1000);
        Order order = orders.create(uid, pack.id(), 1, "ro-rf1");
        payments.pay(uid, order.id(), "rp-rf1");
        fulfillment.runOnce();
        assertEquals(OrderStatus.FULFILLED, orders.get(order.id()).status());

        assertTrue(wallet.postpaidCharge(uid, "consume-rf1", 30, LocalDateTime.now(clock)));

        var overLimit = assertThrows(PaymentExceptions.RefundNotAllowedException.class,
                () -> refunds.refund(uid, order.id(), 800L, "超额", "rk-rf1a"));
        assertEquals("超过可退上限", overLimit.getMessage());
        assertEquals(0, refundMapper.sumSucceededByPayment(succeededPaymentId(order.id())));

        Refund refund = refunds.refund(uid, order.id(), null, "部分退款", "rk-rf1b");
        assertEquals(700, refund.amountCents());
        assertEquals(RefundStatus.SUCCEEDED, refund.status());
        assertEquals(700, refundMapper.sumSucceededByPayment(succeededPaymentId(order.id())));
        assertEquals(0, wallet.account(uid).availableCredits());

        CreditLot lot = wallet.lotByOrder(order.id());
        assertEquals(0, lot.remaining());
        assertEquals("REFUNDED", lot.status());

        var drained = assertThrows(PaymentExceptions.RefundNotAllowedException.class,
                () -> refunds.refund(uid, order.id(), null, "再次退款", "rk-rf1c"));
        assertEquals("无可退金额", drained.getMessage());
        assertEquals(OrderStatus.FULFILLED, orders.get(order.id()).status());
        assertEquals(0L, payLedger.imbalance());
        assertEquals(0L, tokenLedger.imbalance());
    }

    @Test
    void paidUnfulfilledOrderRefundsFullAmountWithoutClaw() {
        long uid = uid("rf2");
        Product pack = products.create("rp-pack2", "退款包B", 100, 1000);
        Order order = orders.create(uid, pack.id(), 1, "ro-rf2");
        payments.pay(uid, order.id(), "rp-rf2");

        Refund refund = refunds.refund(uid, order.id(), null, "未履约退款", "rk-rf2a");
        assertEquals(1000, refund.amountCents());
        assertEquals(OrderStatus.REFUNDED, orders.get(order.id()).status());
        assertTrue(wallet.lots(uid).isEmpty());
        assertEquals(0L, payLedger.imbalance());
        assertEquals(0L, tokenLedger.imbalance());
    }

    @Test
    void partialRefundsKeepStatusUntilFullyRefunded() {
        long uid = uid("rf3");
        Product pack = products.create("rp-pack3", "退款包C", 100, 1000);
        Order order = orders.create(uid, pack.id(), 1, "ro-rf3");
        payments.pay(uid, order.id(), "rp-rf3");

        Refund first = refunds.refund(uid, order.id(), 400L, "先退部分", "rk-rf3a");
        assertEquals(400, first.amountCents());
        assertEquals(OrderStatus.PAID, orders.get(order.id()).status());

        Refund second = refunds.refund(uid, order.id(), null, "退清", "rk-rf3b");
        assertEquals(600, second.amountCents());
        assertEquals(OrderStatus.REFUNDED, orders.get(order.id()).status());
        assertEquals(1000, refundMapper.sumSucceededByPayment(succeededPaymentId(order.id())));
    }

    @Test
    void paidEventOnRefundedOrderIsSkippedAndPublished() {
        long uid = uid("rf4");
        Product pack = products.create("rp-pack4", "退款包D", 100, 1000);
        Order order = orders.create(uid, pack.id(), 1, "ro-rf4");
        payments.pay(uid, order.id(), "rp-rf4");
        fulfillment.runOnce();
        assertEquals(OrderStatus.FULFILLED, orders.get(order.id()).status());
        assertEquals(100, wallet.account(uid).availableCredits());

        Refund refund = refunds.refund(uid, order.id(), null, "退清", "rk-rf4a");
        assertEquals(1000, refund.amountCents());
        assertEquals(OrderStatus.REFUNDED, orders.get(order.id()).status());
        assertEquals(0, wallet.account(uid).availableCredits());

        outboxWriter.append("order", order.id(), "order.paid",
                "{\"orderId\":" + order.id() + "}", LocalDateTime.now(clock));
        double skippedBefore = meterRegistry.counter("fulfillment_skipped_total").count();
        int auditBefore = audits.countByAction("FULFILLMENT_SKIPPED");
        fulfillment.runOnce();
        assertEquals(skippedBefore + 1,
                meterRegistry.counter("fulfillment_skipped_total").count());
        // V2-D09 条款 6-1：skip 必须落审计。
        assertEquals(auditBefore + 1, audits.countByAction("FULFILLMENT_SKIPPED"));
        assertTrue(outbox.findDueByType("order.paid", LocalDateTime.now(clock).plusSeconds(1), 100)
                .stream().noneMatch(event -> event.aggregateId() == order.id()));
        assertTrue(wallet.lots(uid).stream().allMatch(lot -> "REFUNDED".equals(lot.status())));
    }

    @Test
    void flashSaleRecordsLimitSnapshotAndValidatesAgainstIt() throws Exception {
        String token = register("fs1");
        long uid = users.findByUsername("fs1").id();
        Product pack = products.create("rp-fs1", "秒杀快照包", 100, 100);
        LocalDateTime now = LocalDateTime.now(clock);
        Activity activity = flashSales.create(pack.id(), "快照活动", 5000, 10, 2,
                now.minusMinutes(1), now.plusHours(1));

        Order first = flashSales.purchase(uid, activity.id(), "fs-1");
        assertEquals(50, first.amountCents());
        assertEquals(50, orders.item(first.id()).unitPriceCents());
        Long snapshot = jdbc.queryForObject(
                "SELECT limit_snapshot FROM fs_user_quotas WHERE activity_id = ? AND user_id = ?",
                Long.class, activity.id(), uid);
        assertEquals(2L, snapshot);

        jdbc.update("UPDATE fs_activities SET per_user_limit = 5 WHERE id = ?", activity.id());
        flashSales.purchase(uid, activity.id(), "fs-2");
        assertThrows(FlashSaleExceptions.LimitReachedException.class,
                () -> flashSales.purchase(uid, activity.id(), "fs-3"));
        assertEquals(2, countUsed(activity.id(), uid));
    }

    private int countUsed(long activityId, long userId) {
        Integer used = jdbc.queryForObject(
                "SELECT used FROM fs_user_quotas WHERE activity_id = ? AND user_id = ?",
                Integer.class, activityId, userId);
        return used == null ? 0 : used;
    }

    private long succeededPaymentId(long orderId) {
        Long paymentId = jdbc.queryForObject(
                "SELECT id FROM pay_payments WHERE order_id = ? AND status = 'SUCCEEDED'",
                Long.class, orderId);
        return paymentId == null ? 0 : paymentId;
    }

    @Test
    void nonDivisiblePricePartialRefundsDoNotLeakCredits() {
        // B1 反例：价格 1000 分 / 3 credits（非整除单价）。
        long uid = uid("rf5");
        Product pack = products.create("rp-pack5", "非整除包", 3, 1000);
        Order order = orders.create(uid, pack.id(), 1, "ro-rf5");
        payments.pay(uid, order.id(), "rp-rf5");
        fulfillment.runOnce();
        assertTrue(wallet.postpaidCharge(uid, "consume-rf5", 1, LocalDateTime.now(clock)));

        Refund refund = refunds.refund(uid, order.id(), null, "首退", "rk-rf5a");
        // creditBound = ⌊2·1000/3⌋ = 666；claw = ⌈666·3/1000⌉ = 2（进位，价值 666.67 分 ≥ 666）。
        assertEquals(666, refund.amountCents());
        CreditLot lot = wallet.lotByOrder(order.id());
        assertEquals(0, lot.remaining());
        assertEquals("REFUNDED", lot.status());

        var drained = assertThrows(PaymentExceptions.RefundNotAllowedException.class,
                () -> refunds.refund(uid, order.id(), null, "再退", "rk-rf5b"));
        assertEquals("无可退金额", drained.getMessage());
        assertEquals(0L, payLedger.imbalance());
        assertEquals(0L, tokenLedger.imbalance());
    }

    @Test
    void concurrentDistinctKeyRefundsCannotOverRefund() throws Exception {
        // B2 反例：不同 Idempotency-Key 并发退款，无锁时双双读到全额可退。
        long uid = uid("rf6");
        Product pack = products.create("rp-pack6", "并发退款包", 3, 1000);
        Order order = orders.create(uid, pack.id(), 1, "ro-rf6");
        payments.pay(uid, order.id(), "rp-rf6");
        fulfillment.runOnce();

        java.util.concurrent.ExecutorService pool =
                java.util.concurrent.Executors.newFixedThreadPool(2);
        java.util.concurrent.CountDownLatch ready = new java.util.concurrent.CountDownLatch(2);
        java.util.concurrent.CountDownLatch go = new java.util.concurrent.CountDownLatch(1);
        java.util.List<java.util.concurrent.Future<Exception>> results = new java.util.ArrayList<>();
        for (int i = 0; i < 2; i++) {
            final String key = "rk-rf6" + i;
            results.add(pool.submit(() -> {
                ready.countDown();
                go.await();
                try {
                    refunds.refund(uid, order.id(), 400L, "并发退", key);
                    return null;
                } catch (RuntimeException error) {
                    return error;
                }
            }));
        }
        assertTrue(ready.await(5, java.util.concurrent.TimeUnit.SECONDS));
        go.countDown();
        int succeeded400 = 0;
        for (java.util.concurrent.Future<Exception> result : results) {
            Exception error = result.get(10, java.util.concurrent.TimeUnit.SECONDS);
            if (error == null) {
                succeeded400++;
            }
        }
        pool.shutdownNow();
        // 支付行锁串行化后：至多一笔 400 成功（第二笔被 allowedMax=333 拒绝）。
        assertTrue(succeeded400 <= 1);
        assertTrue(refundMapper.sumSucceededByPayment(succeededPaymentId(order.id())) <= 400);
        assertEquals(0L, payLedger.imbalance());
        assertEquals(0L, tokenLedger.imbalance());
    }

    @Test
    void partiallyRefundedPaidOrderIsNotFulfilledByLatePaidEvent() {
        // B3 反例：PAID 未履约期间发生部分退款，迟到 paid 事件不得发放 credits。
        long uid = uid("rf7");
        Product pack = products.create("rp-pack7", "先退后到包", 100, 1000);
        Order order = orders.create(uid, pack.id(), 1, "ro-rf7");
        payments.pay(uid, order.id(), "rp-rf7");
        assertEquals(OrderStatus.PAID, orders.get(order.id()).status());

        Refund refund = refunds.refund(uid, order.id(), 400L, "履约前部分退", "rk-rf7a");
        assertEquals(400, refund.amountCents());
        assertEquals(OrderStatus.PAID, orders.get(order.id()).status());

        // payments.pay 已自动入队一条 order.paid；先标记已发布，仅保留手工追加的迟到事件。
        outbox.findDueByType("order.paid", LocalDateTime.now(clock).plusSeconds(1), 100)
                .stream().filter(event -> event.aggregateId() == order.id())
                .forEach(event -> outbox.markPublished(event.id(), LocalDateTime.now(clock)));
        outboxWriter.append("order", order.id(), "order.paid",
                "{\"orderId\":" + order.id() + "}", LocalDateTime.now(clock));
        double skippedBefore = meterRegistry.counter("fulfillment_skipped_total").count();
        int auditBefore = audits.countByAction("FULFILLMENT_SKIPPED");
        fulfillment.runOnce();
        assertEquals(skippedBefore + 1,
                meterRegistry.counter("fulfillment_skipped_total").count());
        assertEquals(auditBefore + 1, audits.countByAction("FULFILLMENT_SKIPPED"));
        assertTrue(wallet.lots(uid).isEmpty());
        assertEquals(OrderStatus.PAID, orders.get(order.id()).status());
        assertEquals(0L, payLedger.imbalance());
        assertEquals(0L, tokenLedger.imbalance());
    }

    private void insertRule(String provider, String model, long inputPerK, long outputPerK,
                            long reasoningPerK, long cachedPerK, String effectiveFrom) {
        jdbc.update("""
                INSERT INTO qt_pricing_rules
                    (provider, model, input_credits_per_k, output_credits_per_k,
                     reasoning_credits_per_k, cached_credits_per_k, effective_from, active, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, TRUE, ?)
                """, provider, model, inputPerK, outputPerK, reasoningPerK, cachedPerK,
                effectiveFrom, effectiveFrom);
    }

    private QuotaService.UsageCommand usage(String reservationNo, long prompt, long completion,
                                            String provider, String model) {
        return new QuotaService.UsageCommand(reservationNo, "SUCCESS", prompt, completion,
                0, 0, 0, 1, 0, 0, "chat", LocalDateTime.now(clock), provider, model);
    }

    private long uid(String username) {
        try {
            register(username);
        } catch (Exception error) {
            throw new IllegalStateException(error);
        }
        return users.findByUsername(username).id();
    }

    private String register(String username) throws Exception {
        String body = "{\"username\":\"" + username + "\",\"password\":\"Password123\","
                + "\"displayName\":\"" + username + "\"}";
        String response = mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders
                        .post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON).content(body))
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
        return JsonPath.read(response, "$.accessToken");
    }
}
