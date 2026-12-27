"""Static security regression tests for the Bridge V3 task-runner workflow."""
import unittest
from pathlib import Path

WORKFLOW = (
    Path(__file__).resolve().parents[1]
    / ".github" / "workflows" / "bridge-v3-task-runner.yml"
)


class BridgeV3RunnerWorkflowSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = WORKFLOW.read_text(encoding="utf-8")
        cls.task_job = cls.source.split("  isolated-task:\n", 1)[1].split(
            "\n  report-result:\n", 1
        )[0]
        cls.report_job = cls.source.split("  report-result:\n", 1)[1]

    def test_jobs_have_disjoint_minimal_permissions(self):
        self.assertIn("permissions: {}\n", self.source)
        self.assertIn("      contents: read", self.task_job)
        self.assertNotIn("issues: write", self.task_job)
        self.assertIn("      issues: write", self.report_job)
        self.assertNotIn("contents: write", self.report_job)

    def test_task_job_has_no_issue_write_token(self):
        self.assertNotIn("GH_TOKEN", self.task_job)
        self.assertNotIn("issues: write", self.task_job)
        self.assertIn("VERIFY_TOKEN: ${{ github.token }}", self.task_job)
        self.assertIn("/compare/", self.task_job)
        self.assertIn('merge_base_commit.get("sha") != target', self.task_job)
        self.assertNotIn("git fetch --no-tags origin", self.task_job)

    def test_report_job_never_checks_out_or_executes_repository_code(self):
        self.assertNotIn("actions/checkout", self.report_job)
        self.assertNotIn("pip install", self.report_job)
        self.assertIn("actions/download-artifact@", self.report_job)
        self.assertIn("python - <<'PY'", self.report_job)

    def test_only_report_job_receives_github_token(self):
        self.assertNotIn("GH_TOKEN", self.task_job)
        self.assertIn("GH_TOKEN: ${{ github.token }}", self.report_job)
        self.assertIn("if: ${{ always() && github.actor == 'hambasahayasejagat-netizen' }}", self.report_job)

    def test_task_output_is_bounded_and_marked_untrusted(self):
        self.assertIn("tail -c 12000", self.task_job)
        self.assertIn("actions/upload-artifact@", self.task_job)
        self.assertIn("UNTRUSTED_OUTPUT_TAIL_BEGIN", self.report_job)
        self.assertIn("os.read(fd, 12000)", self.report_job)

    def test_report_rejects_symlink_and_non_regular_artifact_paths(self):
        self.assertIn("os.O_NOFOLLOW", self.report_job)
        self.assertIn("os.fstat(fd)", self.report_job)
        self.assertIn("stat.S_ISREG(metadata.st_mode)", self.report_job)

if __name__ == "__main__":
    unittest.main()
