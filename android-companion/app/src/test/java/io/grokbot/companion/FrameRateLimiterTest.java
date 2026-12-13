package io.grokbot.companion;

import org.junit.Test;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public final class FrameRateLimiterTest {
    @Test
    public void allowsFirstFrameImmediately() {
        FrameRateLimiter limiter = new FrameRateLimiter(1000);
        assertTrue(limiter.shouldCapture(0));
    }

    @Test
    public void rejectsFramesBeforeIntervalAndAllowsExactBoundary() {
        FrameRateLimiter limiter = new FrameRateLimiter(1000);
        assertTrue(limiter.shouldCapture(5000));
        assertFalse(limiter.shouldCapture(5999));
        assertTrue(limiter.shouldCapture(6000));
    }

    @Test
    public void intervalIsMeasuredFromMostRecentAcceptedFrame() {
        FrameRateLimiter limiter = new FrameRateLimiter(1000);
        assertTrue(limiter.shouldCapture(100));
        assertFalse(limiter.shouldCapture(900));
        assertTrue(limiter.shouldCapture(1100));
        assertFalse(limiter.shouldCapture(1500));
        assertTrue(limiter.shouldCapture(2100));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsZeroInterval() {
        new FrameRateLimiter(0);
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsNegativeInterval() {
        new FrameRateLimiter(-1);
    }
}
