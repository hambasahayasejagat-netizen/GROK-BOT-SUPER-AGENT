import unittest

from grok_v2.agent_core import AgentCore


class TestAgentCore(unittest.TestCase):
    def setUp(self):
        self.agent = AgentCore()

    def test_classifies_supported_intents(self):
        cases = {
            "Buat tugas untuk besok": "tasks",
            "Simpan catatan penting ini": "memory",
            "Analisis screenshot RollerCoin": "game_vision",
            "Optimalkan Mining Power saya": "game_strategy",
            "Jelaskan cara kerja aplikasi": "chat",
        }
        for request, expected in cases.items():
            with self.subTest(request=request):
                self.assertEqual(self.agent.create_plan(request)["intent"], expected)

    def test_strategy_plan_is_non_executable(self):
        plan = self.agent.create_plan("Optimalkan Mining Power saya seoptimal mungkin")
        self.assertEqual(plan["intent"], "game_strategy")
        self.assertEqual(plan["mode"], "planning_only")
        self.assertFalse(plan["execution_enabled"])
        self.assertFalse(plan["allowed_to_execute"])
        self.assertTrue(plan["approval_required"])
        self.assertTrue(plan["steps"])

    def test_plan_is_always_non_executable_and_requires_approval(self):
        plan = self.agent.create_plan("Buat tugas pemeriksaan")
        self.assertEqual(plan["mode"], "planning_only")
        self.assertFalse(plan["execution_enabled"])
        self.assertFalse(plan["allowed_to_execute"])
        self.assertTrue(plan["approval_required"])
        self.assertTrue(plan["steps"])

    def test_plan_ids_are_unique(self):
        first = self.agent.create_plan("Halo")
        second = self.agent.create_plan("Halo")
        self.assertNotEqual(first["plan_id"], second["plan_id"])

    def test_rejects_empty_non_text_and_oversized_requests(self):
        for request in ("", "   ", None, 123, "x" * 1001):
            with self.subTest(request=repr(request)):
                with self.assertRaises(ValueError):
                    self.agent.create_plan(request)

    def test_accepts_boundary_length(self):
        plan = self.agent.create_plan("x" * AgentCore.MAX_REQUEST_LENGTH)
        self.assertEqual(plan["intent"], "chat")


if __name__ == "__main__":
    unittest.main()
