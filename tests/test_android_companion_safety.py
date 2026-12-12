import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "android-companion" / "app" / "src" / "main"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


class AndroidCompanionSafetyTests(unittest.TestCase):
    def test_manifest_declares_only_required_capture_permissions(self):
        manifest = ET.parse(ANDROID / "AndroidManifest.xml").getroot()
        permissions = {
            item.attrib.get(ANDROID_NS + "name")
            for item in manifest.findall("uses-permission")
        }
        self.assertTrue({
            "android.permission.INTERNET",
            "android.permission.FOREGROUND_SERVICE",
            "android.permission.FOREGROUND_SERVICE_MEDIA_PROJECTION",
            "android.permission.POST_NOTIFICATIONS",
        }.issubset(permissions))
        self.assertFalse({
            "android.permission.SYSTEM_ALERT_WINDOW",
            "android.permission.WRITE_SECURE_SETTINGS",
            "android.permission.BIND_ACCESSIBILITY_SERVICE",
            "android.permission.RECEIVE_BOOT_COMPLETED",
        } & permissions)

    def test_manifest_has_non_exported_projection_foreground_service_only(self):
        manifest = ET.parse(ANDROID / "AndroidManifest.xml").getroot()
        application = manifest.find("application")
        services = application.findall("service")
        self.assertEqual(len(services), 1)
        service = services[0]
        self.assertEqual(
            service.attrib.get(ANDROID_NS + "name"),
            ".ScreenCaptureService",
        )
        self.assertEqual(service.attrib.get(ANDROID_NS + "exported"), "false")
        self.assertEqual(
            service.attrib.get(ANDROID_NS + "foregroundServiceType"),
            "mediaProjection",
        )
        self.assertEqual(application.findall("receiver"), [])

    def test_cleartext_network_policy_is_limited_to_localhost(self):
        config = ET.parse(ANDROID / "res" / "xml" / "network_security_config.xml").getroot()
        base = config.find("base-config")
        self.assertEqual(base.attrib.get("cleartextTrafficPermitted"), "false")
        domains = config.findall("domain-config")
        self.assertEqual(len(domains), 1)
        self.assertEqual(domains[0].attrib.get("cleartextTrafficPermitted"), "true")
        self.assertEqual(domains[0].findtext("domain"), "localhost")

    def test_transport_is_fixed_local_no_proxy_and_no_redirect(self):
        service = (
            ANDROID / "java" / "io" / "grokbot" / "companion"
            / "ScreenCaptureService.java"
        ).read_text(encoding="utf-8")
        self.assertIn('http://localhost:5000/game-vision/live-frame', service)
        self.assertIn("Proxy.NO_PROXY", service)
        self.assertIn("setInstanceFollowRedirects(false)", service)
        self.assertNotIn("AccessibilityService", service)
        self.assertNotIn("dispatchGesture", service)
        self.assertNotIn("ProcessBuilder", service)
        self.assertNotIn("Runtime.getRuntime", service)

    def test_android_transport_matches_flask_pairing_contract(self):
        service = (
            ANDROID / "java" / "io" / "grokbot" / "companion"
            / "ScreenCaptureService.java"
        ).read_text(encoding="utf-8")
        backend = (ROOT / "app.py").read_text(encoding="utf-8")
        vision_service = (ROOT / "game_vision_service.py").read_text(encoding="utf-8")

        self.assertIn('http://localhost:5000/game-vision/live-frame', service)
        self.assertIn('@app.post("/game-vision/live-frame")', backend)
        self.assertIn('request.headers.get("X-Game-Vision-Token", "")', backend)
        self.assertIn('setRequestProperty("X-Game-Vision-Token", pairingToken)', service)
        self.assertIn('setRequestProperty("Content-Type", "image/jpeg")', service)
        self.assertIn('request.mimetype != "image/jpeg"', backend)
        self.assertIn('secrets.token_urlsafe(32)', backend)
        self.assertIn('[A-Za-z0-9_-]{40,60}', service)
        self.assertIn('MAX_LIVE_FRAME_SIZE = 2 * 1024 * 1024', vision_service)
        self.assertIn('MAX_FRAME_BYTES = 2 * 1024 * 1024', service)
        self.assertIn('app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000"))', backend)


if __name__ == "__main__":
    unittest.main()
