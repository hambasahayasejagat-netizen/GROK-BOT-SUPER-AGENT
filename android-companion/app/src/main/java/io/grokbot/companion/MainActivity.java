package io.grokbot.companion;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

public final class MainActivity extends Activity {
    private static final int REQUEST_CAPTURE = 501;
    private static final int REQUEST_NOTIFICATIONS = 502;

    private MediaProjectionManager projectionManager;
    private EditText pairingTokenInput;
    private TextView statusView;
    private String pendingPairingToken;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        projectionManager = (MediaProjectionManager) getSystemService(MEDIA_PROJECTION_SERVICE);
        buildUi();
    }

    private void buildUi() {
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        int padding = dp(20);
        content.setPadding(padding, padding, padding, padding);

        TextView title = new TextView(this);
        title.setText("GROK Game Vision Companion");
        title.setTextSize(22);
        content.addView(title, matchWrap());

        TextView explanation = new TextView(this);
        explanation.setText(
                "Tempel kode pasangan dari dashboard Termux. Observasi layar hanya dimulai "
                + "setelah kamu menekan Mulai dan menyetujui dialog sistem Android. "
                + "Frame dikirim hanya ke localhost pada perangkat ini. Tidak ada klik, "
                + "input, taruhan, atau kendali game."
        );
        explanation.setTextSize(15);
        explanation.setPadding(0, dp(12), 0, dp(12));
        content.addView(explanation, matchWrap());

        pairingTokenInput = new EditText(this);
        pairingTokenInput.setSingleLine(true);
        pairingTokenInput.setInputType(InputType.TYPE_CLASS_TEXT
                | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        pairingTokenInput.setHint("Kode pasangan 5 menit");
        content.addView(pairingTokenInput, matchWrap());

        Button startButton = new Button(this);
        startButton.setText("Mulai Observasi");
        startButton.setOnClickListener(view -> requestCapture());
        content.addView(startButton, matchWrap());

        Button stopButton = new Button(this);
        stopButton.setText("Hentikan Observasi");
        stopButton.setOnClickListener(view -> stopCaptureService());
        content.addView(stopButton, matchWrap());

        statusView = new TextView(this);
        statusView.setText("Belum ada sesi observasi aktif.");
        statusView.setTextSize(14);
        statusView.setPadding(0, dp(16), 0, 0);
        content.addView(statusView, matchWrap());

        ScrollView scroll = new ScrollView(this);
        scroll.addView(content);
        setContentView(scroll);
    }

    private void requestCapture() {
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            statusView.setText("Izinkan notifikasi agar sesi observasi selalu terlihat, lalu tekan Mulai lagi.");
            requestPermissions(
                    new String[]{Manifest.permission.POST_NOTIFICATIONS},
                    REQUEST_NOTIFICATIONS
            );
            return;
        }
        String token = pairingTokenInput.getText().toString().trim();
        if (!token.matches("[A-Za-z0-9_-]{40,60}")) {
            statusView.setText("Kode pasangan tidak valid. Buat kode baru dari dashboard.");
            return;
        }
        if (projectionManager == null) {
            statusView.setText("MediaProjection tidak tersedia pada perangkat ini.");
            return;
        }
        pendingPairingToken = token;
        statusView.setText("Menunggu persetujuan screen capture dari Android...");
        startActivityForResult(projectionManager.createScreenCaptureIntent(), REQUEST_CAPTURE);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQUEST_CAPTURE) {
            return;
        }
        if (resultCode != RESULT_OK || data == null || pendingPairingToken == null) {
            pendingPairingToken = null;
            statusView.setText("Persetujuan screen capture dibatalkan.");
            return;
        }

        Intent service = new Intent(this, ScreenCaptureService.class);
        service.putExtra(ScreenCaptureService.EXTRA_RESULT_CODE, resultCode);
        service.putExtra(ScreenCaptureService.EXTRA_RESULT_DATA, data);
        service.putExtra(ScreenCaptureService.EXTRA_PAIRING_TOKEN, pendingPairingToken);
        pendingPairingToken = null;

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(service);
        } else {
            startService(service);
        }
        pairingTokenInput.setText("");
        statusView.setText("Permintaan observasi dikirim. Lihat notifikasi foreground untuk status dan tombol berhenti.");
    }

    private void stopCaptureService() {
        Intent service = new Intent(this, ScreenCaptureService.class);
        service.setAction(ScreenCaptureService.ACTION_STOP);
        startService(service);
        statusView.setText("Perintah berhenti dikirim ke companion.");
    }

    private LinearLayout.LayoutParams matchWrap() {
        return new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
        );
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
