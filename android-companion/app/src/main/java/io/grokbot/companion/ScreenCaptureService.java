package io.grokbot.companion;

import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.SystemClock;
import android.util.DisplayMetrics;
import android.view.WindowManager;

import java.io.ByteArrayOutputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.nio.ByteBuffer;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

public final class ScreenCaptureService extends Service {
    public static final String ACTION_STOP = "io.grokbot.companion.STOP_CAPTURE";
    public static final String EXTRA_RESULT_CODE = "projection_result_code";
    public static final String EXTRA_RESULT_DATA = "projection_result_data";
    public static final String EXTRA_PAIRING_TOKEN = "pairing_token";

    private static final String CHANNEL_ID = "grok_game_vision_capture";
    private static final int NOTIFICATION_ID = 7201;
    private static final String LOCAL_FRAME_URL =
            "http://localhost:5000/game-vision/live-frame";
    private static final int MAX_FRAME_BYTES = 2 * 1024 * 1024;

    private final AtomicBoolean stopping = new AtomicBoolean(false);
    private final AtomicBoolean sendInProgress = new AtomicBoolean(false);
    private final FrameRateLimiter frameRateLimiter = new FrameRateLimiter(1000);

    private MediaProjection mediaProjection;
    private MediaProjection.Callback projectionCallback;
    private VirtualDisplay virtualDisplay;
    private ImageReader imageReader;
    private HandlerThread captureThread;
    private Handler captureHandler;
    private ExecutorService sender;
    private String pairingToken;
    private int screenWidth;
    private int screenHeight;
    private int densityDpi;
    private int consecutiveTransportFailures = 0;

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            stopCapture();
            return START_NOT_STICKY;
        }
        if (mediaProjection != null) {
            return START_NOT_STICKY;
        }
        if (intent == null) {
            stopSelf();
            return START_NOT_STICKY;
        }

        int resultCode = intent.getIntExtra(EXTRA_RESULT_CODE, 0);
        Intent resultData = getResultData(intent);
        pairingToken = intent.getStringExtra(EXTRA_PAIRING_TOKEN);
        if (resultCode != Activity.RESULT_OK || resultData == null
                || pairingToken == null
                || !pairingToken.matches("[A-Za-z0-9_-]{40,60}")) {
            stopSelf();
            return START_NOT_STICKY;
        }

        createNotificationChannel();
        startAsForeground();

        try {
            MediaProjectionManager manager =
                    (MediaProjectionManager) getSystemService(MEDIA_PROJECTION_SERVICE);
            mediaProjection = manager.getMediaProjection(resultCode, resultData);
            if (mediaProjection == null) {
                stopCapture();
                return START_NOT_STICKY;
            }

            DisplayMetrics metrics = new DisplayMetrics();
            WindowManager windowManager = (WindowManager) getSystemService(WINDOW_SERVICE);
            windowManager.getDefaultDisplay().getRealMetrics(metrics);
            screenWidth = metrics.widthPixels;
            screenHeight = metrics.heightPixels;
            densityDpi = metrics.densityDpi;

            captureThread = new HandlerThread("grok-screen-capture");
            captureThread.start();
            captureHandler = new Handler(captureThread.getLooper());
            sender = Executors.newSingleThreadExecutor();

            imageReader = ImageReader.newInstance(
                    screenWidth, screenHeight, PixelFormat.RGBA_8888, 2
            );
            imageReader.setOnImageAvailableListener(this::captureLatestImage, captureHandler);

            projectionCallback = new MediaProjection.Callback() {
                @Override
                public void onStop() {
                    stopCapture();
                }
            };
            mediaProjection.registerCallback(projectionCallback, captureHandler);

            virtualDisplay = mediaProjection.createVirtualDisplay(
                    "GrokGameVision",
                    screenWidth,
                    screenHeight,
                    densityDpi,
                    DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                    imageReader.getSurface(),
                    null,
                    captureHandler
            );
            updateNotification("Observasi aktif — maksimal satu frame per detik.");
        } catch (SecurityException | IllegalStateException exception) {
            updateNotification("Screen capture tidak dapat dimulai. Buka companion dan coba lagi.");
            stopCapture();
        }
        return START_NOT_STICKY;
    }

    private Intent getResultData(Intent intent) {
        if (Build.VERSION.SDK_INT >= 33) {
            return intent.getParcelableExtra(EXTRA_RESULT_DATA, Intent.class);
        }
        //noinspection deprecation
        return intent.getParcelableExtra(EXTRA_RESULT_DATA);
    }

    private void startAsForeground() {
        Notification notification = buildNotification(
                "Menyiapkan persetujuan screen capture..."
        );
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(
                    NOTIFICATION_ID,
                    notification,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION
            );
        } else {
            startForeground(NOTIFICATION_ID, notification);
        }
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel channel = new NotificationChannel(
                    CHANNEL_ID,
                    "GROK Game Vision",
                    NotificationManager.IMPORTANCE_LOW
            );
            channel.setDescription("Status observasi layar RollerCoin yang dimulai pengguna.");
            NotificationManager manager =
                    (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            manager.createNotificationChannel(channel);
        }
    }

    private Notification buildNotification(String text) {
        Intent stopIntent = new Intent(this, ScreenCaptureService.class);
        stopIntent.setAction(ACTION_STOP);
        PendingIntent stopPendingIntent = PendingIntent.getService(
                this,
                0,
                stopIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );
        return new Notification.Builder(this, CHANNEL_ID)
                .setContentTitle("GROK Game Vision aktif")
                .setContentText(text)
                .setSmallIcon(android.R.drawable.ic_menu_view)
                .setOngoing(true)
                .addAction(android.R.drawable.ic_media_pause, "Hentikan", stopPendingIntent)
                .build();
    }

    private void updateNotification(String text) {
        NotificationManager manager =
                (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        manager.notify(NOTIFICATION_ID, buildNotification(text));
    }

    private void captureLatestImage(ImageReader reader) {
        Image image = null;
        Bitmap paddedBitmap = null;
        Bitmap croppedBitmap = null;
        Bitmap scaledBitmap = null;
        try {
            image = reader.acquireLatestImage();
            if (image == null || !frameRateLimiter.shouldCapture(SystemClock.elapsedRealtime())) {
                return;
            }

            Image.Plane plane = image.getPlanes()[0];
            ByteBuffer buffer = plane.getBuffer();
            int pixelStride = plane.getPixelStride();
            int rowPadding = plane.getRowStride() - pixelStride * screenWidth;
            int paddedWidth = screenWidth + Math.max(0, rowPadding / pixelStride);

            paddedBitmap = Bitmap.createBitmap(
                    paddedWidth, screenHeight, Bitmap.Config.ARGB_8888
            );
            buffer.rewind();
            paddedBitmap.copyPixelsFromBuffer(buffer);
            croppedBitmap = Bitmap.createBitmap(
                    paddedBitmap, 0, 0, screenWidth, screenHeight
            );
            paddedBitmap.recycle();
            paddedBitmap = null;

            int maxDimension = Math.max(croppedBitmap.getWidth(), croppedBitmap.getHeight());
            if (maxDimension > 768) {
                float scale = 768f / maxDimension;
                int width = Math.max(1, Math.round(croppedBitmap.getWidth() * scale));
                int height = Math.max(1, Math.round(croppedBitmap.getHeight() * scale));
                scaledBitmap = Bitmap.createScaledBitmap(croppedBitmap, width, height, true);
            } else {
                scaledBitmap = croppedBitmap;
                croppedBitmap = null;
            }

            ByteArrayOutputStream output = new ByteArrayOutputStream();
            scaledBitmap.compress(Bitmap.CompressFormat.JPEG, 40, output);
            byte[] jpeg = output.toByteArray();
            if (jpeg.length > 0 && jpeg.length <= MAX_FRAME_BYTES && sender != null
                    && sendInProgress.compareAndSet(false, true)) {
                try {
                    sender.execute(() -> {
                        try {
                            sendFrame(jpeg);
                        } finally {
                            sendInProgress.set(false);
                        }
                    });
                } catch (RuntimeException rejected) {
                    sendInProgress.set(false);
                }
            }
        } catch (RuntimeException exception) {
            updateNotification("Frame tidak dapat diproses; observasi tetap aktif.");
        } finally {
            if (image != null) {
                image.close();
            }
            if (paddedBitmap != null) {
                paddedBitmap.recycle();
            }
            if (croppedBitmap != null) {
                croppedBitmap.recycle();
            }
            if (scaledBitmap != null && scaledBitmap != croppedBitmap) {
                scaledBitmap.recycle();
            }
        }
    }

    private void sendFrame(byte[] jpeg) {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(LOCAL_FRAME_URL).openConnection(Proxy.NO_PROXY);
            connection.setConnectTimeout(2000);
            connection.setReadTimeout(2000);
            connection.setRequestMethod("POST");
            connection.setDoOutput(true);
            connection.setUseCaches(false);
            connection.setInstanceFollowRedirects(false);
            connection.setFixedLengthStreamingMode(jpeg.length);
            connection.setRequestProperty("Content-Type", "image/jpeg");
            connection.setRequestProperty("X-Game-Vision-Token", pairingToken);
            try (OutputStream output = connection.getOutputStream()) {
                output.write(jpeg);
                output.flush();
            }
            int status = connection.getResponseCode();
            if (status == 403 || status == 404 || status == 413 || status == 415) {
                updateNotification("Pairing atau endpoint lokal tidak tersedia. Observasi dihentikan.");
                stopCapture();
            } else if (status == 202) {
                // Keep the foreground notification stable during normal streaming.
                // Updating it for every accepted frame (up to once per second) adds
                // needless notification work and battery overhead.
                consecutiveTransportFailures = 0;
            } else if (status == 429) {
                consecutiveTransportFailures = 0;
                updateNotification("Menunggu batas satu frame per detik.");
            } else {
                consecutiveTransportFailures++;
                updateNotification("Frame belum diterima Termux. Periksa dashboard lokal.");
                if (consecutiveTransportFailures >= 5) {
                    stopCapture();
                }
            }
        } catch (Exception exception) {
            consecutiveTransportFailures++;
            updateNotification("Termux belum terhubung. Frame akan dicoba kembali.");
            if (consecutiveTransportFailures >= 5) {
                stopCapture();
            }
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    private void stopCapture() {
        if (!stopping.compareAndSet(false, true)) {
            return;
        }
        if (imageReader != null) {
            imageReader.setOnImageAvailableListener(null, null);
            imageReader.close();
            imageReader = null;
        }
        if (virtualDisplay != null) {
            virtualDisplay.release();
            virtualDisplay = null;
        }
        if (mediaProjection != null) {
            try {
                if (projectionCallback != null) {
                    mediaProjection.unregisterCallback(projectionCallback);
                }
                mediaProjection.stop();
            } catch (RuntimeException ignored) {
                // Resources are released below even if Android already revoked capture.
            }
            mediaProjection = null;
        }
        if (captureThread != null) {
            captureThread.quitSafely();
            captureThread = null;
            captureHandler = null;
        }
        if (sender != null) {
            sender.shutdownNow();
            sender = null;
        }
        pairingToken = null;
        stopForeground(true);
        stopSelf();
    }

    @Override
    public void onDestroy() {
        stopCapture();
        super.onDestroy();
    }

    @Override
    public void onTaskRemoved(Intent rootIntent) {
        stopCapture();
        super.onTaskRemoved(rootIntent);
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
