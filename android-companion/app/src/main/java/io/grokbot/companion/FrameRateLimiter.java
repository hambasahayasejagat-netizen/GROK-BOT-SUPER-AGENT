package io.grokbot.companion;

public final class FrameRateLimiter {
    private final long intervalMillis;
    private long lastCaptureMillis = Long.MIN_VALUE;

    public FrameRateLimiter(long intervalMillis) {
        if (intervalMillis < 1) {
            throw new IllegalArgumentException("intervalMillis must be positive");
        }
        this.intervalMillis = intervalMillis;
    }

    public synchronized boolean shouldCapture(long nowMillis) {
        if (lastCaptureMillis == Long.MIN_VALUE
                || nowMillis - lastCaptureMillis >= intervalMillis) {
            lastCaptureMillis = nowMillis;
            return true;
        }
        return false;
    }
}
