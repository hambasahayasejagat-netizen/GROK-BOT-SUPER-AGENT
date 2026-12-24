import ast
import unittest
from pathlib import Path


class BridgeV3MonitorHealthIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).resolve().parents[1] / "bridge_agent_v3_candidate.py"
        cls.tree = ast.parse(source.read_text(encoding="utf-8"))

    def test_health_check_reads_real_snapshot_instead_of_static_active_string(self):
        source = Path(__file__).resolve().parents[1] / "bridge_agent_v3_candidate.py"
        text = source.read_text(encoding="utf-8")
        self.assertIn("return _health_check_result(task_id)", text)
        self.assertIn('if action == "health_check":', text)
        self.assertIn('health_lines[0] == "HEALTH: HEALTHY"', text)
        self.assertNotIn('status_lines[0] == "STATUS: Bridge V3 candidate aktif"', text)
        self.assertIn("bridge_v3_health.read_snapshot(HEALTH_STATE)", text)

    def test_monitor_records_startup_success_network_failure_and_stop(self):
        calls = [
            node for node in ast.walk(self.tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_write_health"
        ]
        states = {
            node.args[0].value
            for node in calls
            if node.args and isinstance(node.args[0], ast.Constant)
        }
        self.assertTrue({"STARTING", "HEALTHY", "DEGRADED", "STOPPED"}.issubset(states))

    def test_health_snapshot_never_receives_exception_text(self):
        source = Path(__file__).resolve().parents[1] / "bridge_agent_v3_candidate.py"
        text = source.read_text(encoding="utf-8")
        self.assertIn('"NETWORK_ERROR"', text)
        self.assertIn('"MONITOR_ERROR"', text)
        self.assertNotIn('_write_health("DEGRADED", False, str(exc)', text)


if __name__ == "__main__":
    unittest.main()
