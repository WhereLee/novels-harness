package com.btxt.foundation.quota.service;

import com.btxt.foundation.quota.domain.PricingRule;
import com.btxt.foundation.quota.domain.Reservation;
import com.btxt.foundation.quota.persistence.PricingMapper;
import com.btxt.foundation.quota.persistence.QuotaMapper;
import com.btxt.foundation.wallet.domain.WalletAccount;
import com.btxt.foundation.wallet.service.WalletExceptions;
import com.btxt.foundation.wallet.service.WalletService;
import io.micrometer.core.instrument.MeterRegistry;
import java.time.Clock;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class QuotaService {

    private static final Set<String> JOB_TYPES = Set.of("chat", "knowledge", "profile", "probe", "eval");
    private static final Set<String> OUTCOMES = Set.of("SUCCESS", "CANCELLED", "ERROR");
    private static final String POSTPAID_PREFIX = "postpaid:";

    private final QuotaMapper reservations;
    private final PricingMapper pricing;
    private final WalletService wallet;
    private final Clock clock;
    private final MeterRegistry metrics;
    private final long reserveEstimate;
    private final int reservationTtlMinutes;

    public QuotaService(QuotaMapper reservations, PricingMapper pricing, WalletService wallet,
                        Clock clock, MeterRegistry metrics,
                        @Value("${btxt.quota.reserve-estimate:500}") long reserveEstimate,
                        @Value("${btxt.quota.reservation-ttl-minutes:30}") int reservationTtlMinutes) {
        this.reservations = reservations;
        this.pricing = pricing;
        this.wallet = wallet;
        this.clock = clock;
        this.metrics = metrics;
        this.reserveEstimate = reserveEstimate;
        this.reservationTtlMinutes = reservationTtlMinutes;
    }

    @Transactional
    public Reservation reserve(long userId, String sessionId, String clientMessageId,
                               String jobType, long estimateCredits) {
        if (clientMessageId == null || clientMessageId.isBlank() || clientMessageId.length() > 128) {
            throw new QuotaExceptions.QuotaValidationException("缺少或非法的 clientMessageId");
        }
        if (sessionId == null || sessionId.isBlank() || sessionId.length() > 64) {
            throw new QuotaExceptions.QuotaValidationException("缺少或非法的 sessionId");
        }
        if (!JOB_TYPES.contains(jobType)) {
            throw new QuotaExceptions.QuotaValidationException("非法 job_type");
        }
        String key = "reserve:" + userId + ":" + sessionId + ":" + clientMessageId;
        Reservation existing = reservations.findByKey(key);
        if (existing != null) {
            return existing;
        }
        LocalDateTime now = LocalDateTime.now(clock);
        WalletAccount account = wallet.ensureAccount(userId, now);
        long estimate = estimateCredits > 0 ? Math.min(estimateCredits, reserveEstimate) : reserveEstimate;
        long amount = Math.min(estimate, account.availableCredits());
        if (amount <= 0) {
            throw new WalletExceptions.InsufficientCreditsException("可用 credits 不足，无法预留");
        }
        wallet.freezeForReservation(userId, key, amount, now);
        String reservationNo = "RSV-" + UUID.randomUUID();
        try {
            reservations.insert(reservationNo, userId, sessionId, clientMessageId, jobType,
                    amount, key, now.plusMinutes(reservationTtlMinutes), now);
        } catch (DuplicateKeyException error) {
            Reservation raced = reservations.findByKey(key);
            if (raced != null) {
                return raced;
            }
            throw error;
        }
        metrics.counter("quota_reserved_total").increment();
        return reservations.findByNo(reservationNo);
    }

    @Transactional
    public SettleResult settle(long userId, UsageCommand command) {
        validate(command);
        LocalDateTime now = LocalDateTime.now(clock);
        String key = "usage:" + command.reservationNo();
        if (reservations.countUsageByKey(key) > 0) {
            return idempotentResult(command.reservationNo());
        }
        long actual = actualCredits(command);
        String usageJson = usageJson(command);
        if (command.reservationNo().startsWith(POSTPAID_PREFIX)) {
            boolean charged = wallet.postpaidCharge(userId,
                    command.reservationNo().substring(POSTPAID_PREFIX.length()), actual, now);
            reservations.insertUsage(command.reservationNo(), command.outcome(),
                    command.promptTokens(), command.completionTokens(), command.reasoningTokens(),
                    command.cachedTokens(), command.cacheMissTokens(), command.llmCalls(),
                    command.toolCalls(), command.webCalls(), command.jobType(),
                    command.occurredAt() == null ? now : command.occurredAt(), key, now);
            return new SettleResult(command.reservationNo(), "POSTPAID", actual,
                    charged ? 0 : actual, charged);
        }
        Reservation reservation = reservations.findByNo(command.reservationNo());
        if (reservation == null) {
            throw new QuotaExceptions.ReservationNotFoundException("预留不存在");
        }
        if (!"RESERVED".equals(reservation.status())) {
            reservations.insertUsage(command.reservationNo(), command.outcome(),
                    command.promptTokens(), command.completionTokens(), command.reasoningTokens(),
                    command.cachedTokens(), command.cacheMissTokens(), command.llmCalls(),
                    command.toolCalls(), command.webCalls(), command.jobType(),
                    command.occurredAt() == null ? now : command.occurredAt(), key, now);
            reservations.addLateUnbilled(command.reservationNo(), actual, usageJson, now);
            metrics.counter("quota_late_usage_total").increment();
            return new SettleResult(command.reservationNo(), reservation.status(), 0, actual, false);
        }
        long settled = Math.min(actual, reservation.reservedCredits());
        long unbilled = actual - settled;
        wallet.settleReservation(reservation.userId(), command.reservationNo(),
                reservation.reservedCredits(), settled, now);
        reservations.markSettled(command.reservationNo(), settled, unbilled, usageJson, now);
        reservations.insertUsage(command.reservationNo(), command.outcome(),
                command.promptTokens(), command.completionTokens(), command.reasoningTokens(),
                command.cachedTokens(), command.cacheMissTokens(), command.llmCalls(),
                command.toolCalls(), command.webCalls(), command.jobType(),
                command.occurredAt() == null ? now : command.occurredAt(), key, now);
        metrics.counter("quota_settled_total").increment();
        return new SettleResult(command.reservationNo(), "SETTLED", settled, unbilled, true);
    }

    @Transactional
    public Reservation release(String reservationNo) {
        Reservation reservation = reservations.findByNo(reservationNo);
        if (reservation == null) {
            throw new QuotaExceptions.ReservationNotFoundException("预留不存在");
        }
        if (!"RESERVED".equals(reservation.status())) {
            return reservation;
        }
        LocalDateTime now = LocalDateTime.now(clock);
        if (reservations.markReleased(reservationNo, "RELEASED", now) > 0) {
            wallet.releaseReservation(reservation.userId(), reservationNo,
                    reservation.reservedCredits(), now);
            metrics.counter("quota_released_total").increment();
        }
        return reservations.findByNo(reservationNo);
    }

    @Transactional
    public int expireExpired(LocalDateTime now) {
        List<Reservation> expired = reservations.findExpired(now, 100);
        int count = 0;
        for (Reservation reservation : expired) {
            if (reservations.markReleased(reservation.reservationNo(), "EXPIRED", now) > 0) {
                wallet.releaseReservation(reservation.userId(), reservation.reservationNo(),
                        reservation.reservedCredits(), now);
                metrics.counter("quota_expired_total").increment();
                count++;
            }
        }
        return count;
    }

    @Scheduled(fixedDelayString = "${btxt.quota.expiry-poll-ms:60000}")
    public void expiryPoll() {
        try {
            expireExpired(LocalDateTime.now(clock));
        } catch (RuntimeException ignored) {
            // next poll retries; failures are observable through reservations stuck in RESERVED
        }
    }

    public Reservation get(String reservationNo) {
        return reservations.findByNo(reservationNo);
    }

    private SettleResult idempotentResult(String reservationNo) {
        Reservation reservation = reservations.findByNo(reservationNo);
        if (reservation == null) {
            return new SettleResult(reservationNo, "POSTPAID", 0, 0, true);
        }
        return new SettleResult(reservationNo, reservation.status(), reservation.actualCredits(),
                reservation.unbilledCredits(), true);
    }

    private long actualCredits(UsageCommand command) {
        PricingRule rule = pricing.findDefault();
        if (rule == null) {
            return 0;
        }
        long numerator = command.promptTokens() * rule.inputCreditsPerK()
                + command.completionTokens() * rule.outputCreditsPerK()
                + command.reasoningTokens() * rule.reasoningCreditsPerK()
                + command.cachedTokens() * rule.cachedCreditsPerK();
        return (numerator + 999) / 1000;
    }

    private static String usageJson(UsageCommand command) {
        return "{\"outcome\":\"" + command.outcome() + "\",\"prompt_tokens\":"
                + command.promptTokens() + ",\"completion_tokens\":" + command.completionTokens()
                + ",\"reasoning_tokens\":" + command.reasoningTokens() + ",\"cached_tokens\":"
                + command.cachedTokens() + ",\"cache_miss_tokens\":" + command.cacheMissTokens()
                + ",\"llm_calls\":" + command.llmCalls() + ",\"tool_calls\":" + command.toolCalls()
                + ",\"web_calls\":" + command.webCalls() + ",\"job_type\":\"" + command.jobType()
                + "\"}";
    }

    private static void validate(UsageCommand command) {
        if (command.reservationNo() == null || command.reservationNo().isBlank()) {
            throw new QuotaExceptions.QuotaValidationException("缺少 reservation_no");
        }
        if (!OUTCOMES.contains(command.outcome())) {
            throw new QuotaExceptions.QuotaValidationException("非法 outcome");
        }
        if (!JOB_TYPES.contains(command.jobType())) {
            throw new QuotaExceptions.QuotaValidationException("非法 job_type");
        }
        if (command.promptTokens() < 0 || command.completionTokens() < 0
                || command.reasoningTokens() < 0 || command.cachedTokens() < 0
                || command.cacheMissTokens() < 0 || command.llmCalls() < 0
                || command.toolCalls() < 0 || command.webCalls() < 0) {
            throw new QuotaExceptions.QuotaValidationException("usage 计数必须为非负数");
        }
    }

    public record UsageCommand(String reservationNo, String outcome, long promptTokens,
                               long completionTokens, long reasoningTokens, long cachedTokens,
                               long cacheMissTokens, int llmCalls, int toolCalls, int webCalls,
                               String jobType, LocalDateTime occurredAt) {
    }

    public record SettleResult(String reservationNo, String status, long actualCredits,
                               long unbilledCredits, boolean charged) {
    }
}
