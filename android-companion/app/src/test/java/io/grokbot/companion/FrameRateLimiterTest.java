package io.grokbot.companion;

import org.junit.Test;
import static org.junit.Assert.*;

public class FrameRateLimiterTest {
    @Test
    public void allowsFirstFrameAndThenOnePerInterval() {
        FrameRateLimiter limiter = new FrameRateLimiter(1000);
        assertTrue(limiter.shouldCapture(100));
        assertFalse(limiter.shouldCapture(500));
        assertTrue(limiter.shouldCapture(1100));
        assertFalse(limiter.shouldCapture(1500));
        assertTrue(limiter.shouldCapture(2100));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsNonPositiveInterval() {
        new FrameRateLimiter(0);
    }
}
