import unittest
from unittest.mock import Mock

import bridge_v3_runner


class RunnerValidationTests(unittest.TestCase):
    def test_rejects_unknown_task(self):
        with self.assertRaises(bridge_v3_runner.RunnerDispatchError):
            bridge_v3_runner._validate(
                {"task": "shell", "id": "safe-1", "ref": "main", "target_sha": "a" * 40},
                123,
            )

    def test_rejects_non_sha_target(self):
        with self.assertRaises(bridge_v3_runner.RunnerDispatchError):
            bridge_v3_runner._validate(
                {"task": "python_tests", "id": "safe-1", "ref": "main", "target_sha": "main"},
                123,
            )

    def test_rejects_non_main_ref_and_invalid_comment_id(self):
        payload = {"task": "python_tests", "id": "safe-1", "ref": "feature/test", "target_sha": "a" * 40}
        with self.assertRaises(bridge_v3_runner.RunnerDispatchError):
            bridge_v3_runner._validate(payload, 123)
        payload["ref"] = "main"
        with self.assertRaises(bridge_v3_runner.RunnerDispatchError):
            bridge_v3_runner._validate(payload, 0)

    def test_rejects_git_invalid_ref_components(self):
        for ref in (".hidden", "feature/.hidden", "feature/branch.lock", "feature/"):
            payload = {
                "task": "python_tests",
                "id": "safe-1",
                "ref": ref,
                "target_sha": "a" * 40,
            }
            with self.subTest(ref=ref):
                with self.assertRaises(bridge_v3_runner.RunnerDispatchError):
                    bridge_v3_runner._validate(payload, 123)

    def test_worker_workflow_has_isolation_and_minimal_permissions(self):
        from pathlib import Path

        workflow = Path(".github/workflows/bridge-v3-task-runner.yml").read_text()
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn('test "$GITHUB_REF" = "refs/heads/main"', workflow)
        self.assertIn("test \"$GITHUB_ACTOR\" = \"hambasahayasejagat-netizen\"", workflow)
        self.assertIn("permissions: {}", workflow)
        task_job = workflow.split("  isolated-task:\n", 1)[1].split(
            "\n  report-result:\n", 1
        )[0]
        report_job = workflow.split("  report-result:\n", 1)[1]
        self.assertIn("      contents: read", task_job)
        self.assertNotIn("issues: write", task_job)
        self.assertIn("      issues: write", report_job)
        self.assertNotIn("contents: write", report_job)
        self.assertIn("persist-credentials: false", workflow)
        self.assertIn("Verify target commit belongs to dispatched branch using read-only GitHub API", workflow)
        self.assertIn("VERIFY_TOKEN: ${{ github.token }}", task_job)
        self.assertIn("/compare/", task_job)
        self.assertIn('merge_base_commit.get("sha") != target', task_job)
        self.assertNotIn("git fetch --no-tags origin", task_job)
        self.assertNotIn("GH_TOKEN", task_job)
        execute_step = task_job.split("      - name: Execute fixed task", 1)[1]
        self.assertNotIn("VERIFY_TOKEN", execute_step)
        self.assertNotIn("github.token", execute_step)
        self.assertNotIn("actions/checkout", report_job)
        self.assertIn("actions/download-artifact@", report_job)

    def test_dispatch_requires_http_204(self):
        response = Mock(status_code=204)
        post = Mock(return_value=response)
        result = bridge_v3_runner.dispatch_task(
            {"task": "python_tests", "id": "safe-1", "ref": "main", "target_sha": "a" * 40},
            123, lambda: {"Authorization": "Bearer secret"}, post=post,
        )
        self.assertEqual(result["status"], "DISPATCHED")
        self.assertEqual(post.call_args.kwargs["json"]["inputs"]["source_comment_id"], "123")
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    def test_dispatch_rejects_redirect(self):
        with self.assertRaises(bridge_v3_runner.RunnerDispatchError):
            bridge_v3_runner.dispatch_task(
                {"task": "python_tests", "id": "safe-1", "ref": "main", "target_sha": "a" * 40},
                123, lambda: {}, post=Mock(return_value=Mock(status_code=302)),
            )

    def test_dispatch_rejects_permission_failure_without_response_body(self):
        with self.assertRaisesRegex(bridge_v3_runner.RunnerDispatchError, "HTTP 403"):
            bridge_v3_runner.dispatch_task(
                {"task": "python_tests", "id": "safe-1", "ref": "main", "target_sha": "a" * 40},
                123, lambda: {}, post=Mock(return_value=Mock(status_code=403)),
            )


if __name__ == "__main__":
    unittest.main()
