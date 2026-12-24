package io.grokbot.companion;

import org.junit.Test;
import static org.junit.Assert.*;

public class CaptureSizeTest {
    @Test
    public void scalesLargestDimensionToLimitAndPreservesAspectRatio() {
        CaptureSize size = CaptureSize.fromDisplay(1440, 3200, 480, 768);
        assertEquals(346, size.widthPixels);
        assertEquals(768, size.heightPixels);
        assertEquals(115, size.densityDpi);
        assertTrue(Math.abs(
                (double) size.widthPixels / size.heightPixels - 1440.0 / 3200.0
        ) < 0.001);
    }

    @Test
    public void leavesAlreadySmallDisplayUnchanged() {
        CaptureSize size = CaptureSize.fromDisplay(720, 600, 320, 768);
        assertEquals(720, size.widthPixels);
        assertEquals(600, size.heightPixels);
        assertEquals(320, size.densityDpi);
    }

    @Test
    public void keepsVeryNarrowDimensionsAtLeastOnePixel() {
        CaptureSize size = CaptureSize.fromDisplay(1, 4000, 1, 768);
        assertEquals(1, size.widthPixels);
        assertEquals(768, size.heightPixels);
        assertEquals(1, size.densityDpi);
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsInvalidDimensions() {
        CaptureSize.fromDisplay(0, 1920, 440, 768);
    }
}
