# GROK Game Vision Companion

A small Android companion for explicit, user-started screen observation.

## Pairing and use

1. Start the Flask dashboard on the same Android device.
2. In the dashboard's RollerCoin Game Vision panel, press **Buat Kode Pasangan Android**.
3. Copy the five-minute pairing code into this app.
4. On Android 13+, grant notification permission when prompted; capture will not start without it so the foreground session remains visible.
5. Press **Mulai Observasi** and approve Android's system screen-capture dialog. A persistent foreground notification stays visible while capture is active. Frames are sent at no more than one per second to `http://localhost:5000/game-vision/live-frame`.
6. In the Flask dashboard, press **Analisis Frame Terbaru** when you want the latest local frame sent to Groq.
7. Stop from this app or its persistent notification, or press **Hentikan Observasi** in the dashboard.

## Privacy and safety

- Uses Android MediaProjection consent for each session.
- No boot receiver, hidden capture, root, ADB, AccessibilityService, input injection, taps, or game automation.
- The network client is hard-coded to `localhost`; Android cleartext networking is allowed only for the `localhost` domain.
- The pairing token is held in memory only and is not written to preferences or logs.
- The Flask receiver requires a five-minute token, loopback peer, JPEG content type, 2 MiB maximum frame, and one-frame-per-second rate limit.
- The companion does not contact Groq. Only the separate manual Flask analysis action sends the latest frame to the configured vision model.
- The app does not save screenshots to its own storage.

## Build

The CI workflow builds a debug APK using Java 17, Android Gradle Plugin 9.5.0, Gradle 9.6.0, and Android SDK 35. The APK is published as a 14-day GitHub Actions artifact for testing; it is not a Play Store release.

Android 13 and newer devices are supported by design, but actual MediaProjection and MIUI background behavior still requires on-device validation.
