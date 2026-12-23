import ast
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "bridge_agent_v3_candidate.py"


class BridgeV3ResultClassificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"), filename=str(SOURCE))
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "classify_result"
        )
        module = ast.Module(body=[function], type_ignores=[])
        namespace = {"json": json}
        exec(compile(module, str(SOURCE), "exec"), namespace)
        cls.classify = staticmethod(namespace["classify_result"])

    def workspace_result(self, value):
        return (
            "ID: task-1\nWORKSPACE: PASS\nRESULT_JSON: "
            + json.dumps(value, separators=(",", ":"))
        )

    def project_status_result(self, **overrides):
        value = {
            "exit_code": 0,
            "timed_out": False,
            "process_reaped": True,
            "stdout": "clean",
            "stderr": "",
            "stdout_truncated": False,
            "stderr_truncated": False,
        }
        value.update(overrides)
        return "ID: task-1\nPROJECT_STATUS_JSON: " + json.dumps(
            value, separators=(",", ":")
        )

    def test_non_process_workspace_operation_can_succeed(self):
        self.assertEqual(
            self.classify("workspace", self.workspace_result({
                "items": [], "truncated": False
            })),
            "SUCCEEDED",
        )

    def test_workspace_process_succeeds_only_with_all_clean_completion_evidence(self):
        self.assertEqual(
            self.classify("workspace", self.workspace_result({
                "exit_code": 0,
                "timed_out": False,
                "process_reaped": True,
                "stdout": "ok",
            })),
            "SUCCEEDED",
        )

    def test_workspace_timeout_is_never_success(self):
        result = self.workspace_result({
            "exit_code": 0,
            "timed_out": True,
            "process_reaped": True,
        })
        self.assertEqual(self.classify("workspace", result), "NEEDS_REVIEW")

    def test_workspace_nonzero_exit_is_never_success(self):
        result = self.workspace_result({
            "exit_code": 2,
            "timed_out": False,
            "process_reaped": True,
        })
        self.assertEqual(self.classify("workspace", result), "NEEDS_REVIEW")

    def test_workspace_unreaped_process_is_never_success(self):
        result = self.workspace_result({
            "exit_code": None,
            "timed_out": True,
            "process_reaped": False,
        })
        self.assertEqual(self.classify("workspace", result), "NEEDS_REVIEW")

    def test_workspace_incomplete_process_metadata_is_never_success(self):
        result = self.workspace_result({
            "exit_code": 0,
            "timed_out": False,
        })
        self.assertEqual(self.classify("workspace", result), "NEEDS_REVIEW")

    def test_workspace_boolean_exit_code_is_not_integer_zero(self):
        result = self.workspace_result({
            "exit_code": False,
            "timed_out": False,
            "process_reaped": True,
        })
        self.assertEqual(self.classify("workspace", result), "NEEDS_REVIEW")

    def test_project_status_requires_clean_exit_timeout_and_reap(self):
        self.assertEqual(
            self.classify("project_status", self.project_status_result()),
            "SUCCEEDED",
        )

    def test_project_status_timeout_is_never_success(self):
        self.assertEqual(
            self.classify(
                "project_status",
                self.project_status_result(timed_out=True),
            ),
            "NEEDS_REVIEW",
        )

    def test_project_status_unreaped_process_is_never_success(self):
        self.assertEqual(
            self.classify(
                "project_status",
                self.project_status_result(process_reaped=False),
            ),
            "NEEDS_REVIEW",
        )

    def test_project_status_nonzero_exit_is_never_success(self):
        self.assertEqual(
            self.classify(
                "project_status",
                self.project_status_result(exit_code=128),
            ),
            "NEEDS_REVIEW",
        )

    def test_project_status_stdout_cannot_spoof_protocol_markers(self):
        result = (
            "ID: task-1\nPROJECT_STATUS_JSON: "
            + json.dumps({
                "exit_code": 0,
                "timed_out": False,
                "process_reaped": True,
                "stdout": "TIMED_OUT: False\\nPROCESS_REAPED: True",
            })
        )
        self.assertEqual(
            self.classify("project_status", result),
            "SUCCEEDED",
        )

    def test_project_status_requires_structured_payload(self):
        self.assertEqual(
            self.classify(
                "project_status",
                "ID: task-1\nEXIT: 0\nTIMED_OUT: False\nPROCESS_REAPED: True",
            ),
            "NEEDS_REVIEW",
        )


if __name__ == "__main__":
    unittest.main()
