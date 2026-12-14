package com.btxt.foundation.wallet.service;

public final class WalletExceptions {

    private WalletExceptions() {
    }

    public static class InsufficientCreditsException extends RuntimeException {
        public InsufficientCreditsException(String message) {
            super(message);
        }
    }

    public static class RefundLotUsedException extends RuntimeException {
        public RefundLotUsedException(String message) {
            super(message);
        }
    }

    public static class RefundInsufficientAvailableException extends RuntimeException {
        public RefundInsufficientAvailableException(String message) {
            super(message);
        }
    }

    /** 账户余额与 lot 覆盖不变量不一致：显式业务错误，事务整体回滚并留日志证据。 */
    public static class WalletInconsistencyException extends RuntimeException {
        public WalletInconsistencyException(String message) {
            super(message);
        }
    }
}
