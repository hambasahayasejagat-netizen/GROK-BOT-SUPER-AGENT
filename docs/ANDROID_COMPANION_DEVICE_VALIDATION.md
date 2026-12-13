# Android Companion — Device Validation Checklist

## Important prerequisite

PR #60 has now been merged into `main` (squash commit `12ff1a917b1d784575afdc95cee3ebf9f5e1be13`). The matching Flask pairing and live-frame implementation is now present in the repository, but it has **not yet been deployed to the Termux installation on the phone**. Do not install or start the companion until the Termux checkout is updated and the matching Flask endpoints are verified locally. An older Flask version will return 404; the companion intentionally stops rather than continuing to capture into an unsupported endpoint.

No Termux deployment, APK installation, pairing, or device acceptance test has yet been performed.

## After the matching Flask version is installed

1. Confirm the Flask dashboard is running on the same device at `localhost:5000`.
2. Open the RollerCoin Game Vision panel and press **Buat Kode Pasangan Android**.
3. Install the debug APK downloaded from the successful Android companion GitHub Actions artifact.
4. Open the companion, paste the five-minute pairing code, and press **Mulai Observasi**.
5. Grant Android's notification permission if requested. The app will not start capture without it.
6. Approve the Android system screen-capture dialog. Android may show a further warning that the entire screen will be shared; review it before continuing.
7. Confirm the dashboard's live status shows an active session and a recent frame timestamp.
8. Press **Analisis Frame Terbaru** only when you want the latest local frame sent to Groq.
9. Stop from the companion notification or dashboard. Confirm the pairing status becomes inactive.

## Expected behavior

- One frame per second maximum; each JPEG is limited to 2 MiB.
- Pairing tokens expire after five minutes and are invalidated by the dashboard stop action.
- The companion stops on an expired/invalid token or unsupported endpoint, and after five consecutive transport failures.
- Only the latest frame is retained locally by Flask; the companion does not save screenshot files.
- Groq is called only by the manual **Analisis Frame Terbaru** action, never by frame arrival.
- No clicks, taps, keyboard input, betting, transactions, or game automation are available.

## Device-specific checks

- Verify the persistent foreground notification remains visible while capture is active.
- Verify the system stops capture when the MediaProjection session is revoked.
- Check localhost delivery while Termux is in the foreground and while the companion is foregrounded.
- Observe MIUI battery/background behavior; do not grant broad battery or accessibility privileges merely to keep capture running.
- Verify stopping from the notification and dashboard both terminate the capture session.

## Recovery

If the token expires, stop the companion and create a fresh code in the dashboard. If Termux restarts, create a new pairing code because pairing state is intentionally memory-only. If the Flask endpoint is unavailable, start the matching Flask version before pairing again.
