package io.grokbot.companion;

/** Output dimensions for a downscaled MediaProjection virtual display. */
public final class CaptureSize {
    public final int widthPixels;
    public final int heightPixels;
    public final int densityDpi;

    private CaptureSize(int widthPixels, int heightPixels, int densityDpi) {
        this.widthPixels = widthPixels;
        this.heightPixels = heightPixels;
        this.densityDpi = densityDpi;
    }

    public static CaptureSize fromDisplay(
            int widthPixels, int heightPixels, int densityDpi, int maxDimension
    ) {
        if (widthPixels < 1 || heightPixels < 1 || densityDpi < 1 || maxDimension < 1) {
            throw new IllegalArgumentException("Display dimensions, density, and limit must be positive");
        }
        int largest = Math.max(widthPixels, heightPixels);
        if (largest <= maxDimension) {
            return new CaptureSize(widthPixels, heightPixels, densityDpi);
        }
        double scale = (double) maxDimension / largest;
        int scaledWidth = Math.max(1, (int) Math.round(widthPixels * scale));
        int scaledHeight = Math.max(1, (int) Math.round(heightPixels * scale));
        int scaledDensity = Math.max(1, (int) Math.round(densityDpi * scale));
        return new CaptureSize(scaledWidth, scaledHeight, scaledDensity);
    }
}
