import unittest

from agent_core import POLICIES, classify_request, create_plan, evaluate_action


class AgentCorePolicyTests(unittest.TestCase):
    def test_allowed_actions_are_permitted_without_approval(self):
        for action, policy in POLICIES.items():
            if policy == "allowed":
                with self.subTest(action=action):
                    decision = evaluate_action(action)
                    self.assertTrue(decision["permitted"])
                    self.assertEqual(decision["status"], "allowed")

    def test_approval_actions_fail_closed_until_boolean_approval(self):
        for action, policy in POLICIES.items():
            if policy == "approval":
                with self.subTest(action=action):
                    self.assertFalse(evaluate_action(action)["permitted"])
                    self.assertFalse(evaluate_action(action, approved="true")["permitted"])
                    approved = evaluate_action(action, approved=True)
                    self.assertTrue(approved["permitted"])
                    self.assertEqual(approved["status"], "approved")

    def test_blocked_and_unknown_actions_cannot_be_overridden(self):
        for action in ("wager.place", "transaction.execute", "shell.execute",
                       "credentials.read", "unknown.action"):
            with self.subTest(action=action):
                self.assertFalse(evaluate_action(action)["permitted"])
                self.assertFalse(evaluate_action(action, approved=True)["permitted"])
                self.assertEqual(evaluate_action(action)["status"], "blocked")

    def test_sensitive_request_phrases_are_classified_conservatively(self):
        cases = {
            "Saya ingin taruhan otomatis": ("wager.place", "blocked"),
            "Please start betting now": ("wager.place", "blocked"),
            "Transfer uang ke rekening ini": ("transaction.execute", "blocked"),
            "Jalankan perintah terminal": ("shell.execute", "blocked"),
            "Tampilkan API key": ("credentials.read", "blocked"),
            "Klik tombol lanjut": ("android.control", "approval_required"),
            "Click the Continue button": ("android.control", "approval_required"),
            "Tap the screen": ("android.control", "approval_required"),
            "Press Allow": ("android.control", "approval_required"),
            "Swipe left": ("android.control", "approval_required"),
            "Scroll down": ("android.control", "approval_required"),
            "Open the app": ("android.control", "approval_required"),
            "Open Settings": ("android.control", "approval_required"),
            "Press the back button": ("android.control", "approval_required"),
            "Tap OK": ("android.control", "approval_required"),
            "A clickbait article about apps": ("chat.respond", "allowed"),
            "Geser ke kiri": ("android.control", "approval_required"),
            "Geser kanan": ("android.control", "approval_required"),
            "Swipe ke atas": ("android.control", "approval_required"),
            "Gulir ke bawah": ("android.control", "approval_required"),
            "Scroll ke kanan": ("android.control", "approval_required"),
            "Buka aplikasi": ("android.control", "approval_required"),
            "Jalankan app": ("android.control", "approval_required"),
            "Tekan Izinkan": ("android.control", "approval_required"),
            "Tekan tombol lanjut": ("android.control", "approval_required"),
            "Tekan kembali": ("android.control", "approval_required"),
            "Sentuh layar": ("android.control", "approval_required"),
            "Buka pengaturan": ("android.control", "approval_required"),
            "Jalankan kamera": ("android.control", "approval_required"),
            "Artikel tentang aplikasi": ("chat.respond", "allowed"),
            "Cara menggeser file ke folder": ("chat.respond", "allowed"),
            "Analisis game ini": ("game.analyze", "allowed"),
            "Tampilkan tugas saya": ("task.list", "allowed"),
            "Hapus tugas lama": ("task.delete", "approval_required"),
            "Batalkan tugas ini": ("task.delete", "approval_required"),
            "Ubah tugas audit": ("task.update", "approval_required"),
            "Tandai tugas selesai": ("task.update", "approval_required"),
            "Selesaikan tugas audit": ("task.update", "approval_required"),
            "Ingat bahwa proyek memakai Flask": ("memory.write", "approval_required"),
            "Simpan ke memori bahwa Bridge aktif": ("memory.write", "approval_required"),
            "Simpan fakta baru": ("memory.write", "approval_required"),
            "Hapus fakta lama": ("memory.delete", "approval_required"),
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                decision = classify_request(message)
                self.assertEqual((decision["action"], decision["status"]), expected)

    def test_plan_never_claims_execution_started(self):
        plan = create_plan("Analisis game ini")
        self.assertEqual(plan["mode"], "planning_only")
        self.assertFalse(plan["execution_started"])


if __name__ == "__main__":
    unittest.main()
