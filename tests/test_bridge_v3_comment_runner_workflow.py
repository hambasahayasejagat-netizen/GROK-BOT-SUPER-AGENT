import unittest
from pathlib import Path


class BridgeV3CommentRunnerWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = Path(
            ".github/workflows/bridge-v3-comment-task-runner.yml"
        ).read_text(encoding="utf-8")

    def test_only_issue_comment_created_event_is_registered(self):
        self.assertIn("  issue_comment:\n    types: [created]", self.workflow)
        self.assertNotIn("workflow_dispatch:", self.workflow)

    def test_owner_issue_and_command_are_validated_before_task(self):
        for expected in (
            "github.event.issue.number == 112",
            "github.event.comment.user.login == 'hambasahayasejagat-netizen'",
            'event.get("action") != "created"',
            'event.get("repository", {}).get("full_name") != "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"',
            'comment.get("user", {}).get("login") != "hambasahayasejagat-netizen"',
            'prefix = "GROK-CMD: "',
            'payload.get("action") != "isolated_task"',
            "object_pairs_hook=reject_duplicate_keys",
            "parse_constant=reject_json_constant",
            'set(payload) != {"action", "id", "ref", "target_sha", "task"}',
            '"python_syntax", "python_tests", "gradle_test", "gradle_debug_assemble"',
            'payload.get("ref") != "main"',
            'author not in {"hambasahayasejagat-netizen", "github-actions[bot]"}',
            "Only trusted bridge reports may mark a command processed.",
            "collaborator must not suppress an owner command by spoofing",
            "existing_comments = []",
            "for page_number in range(1, 11):",
            'response.headers.get("Link", "")',
            'if \'rel="next"\' in part:',
            "existing_comments.extend(page)",
            "from urllib.parse import parse_qs, urlsplit",
            "class RejectRedirect(urllib.request.HTTPRedirectHandler):",
            "GitHub comments pagination URL rejected",
            "GitHub comments next-page URL rejected",
            "parts.hostname != \"api.github.com\"",
            "parts.path != \"/repos/hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT/issues/112/comments\"",
            "next_parts.hostname != \"api.github.com\"",
            "page_number + 1",
            "comments pagination exceeds safety bound",
            r'[A-Za-z0-9_-]{1,100}',
            r'[0-9a-f]{40}',
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, self.workflow)

    def test_job_permissions_are_separated(self):
        self.assertIn("permissions: {}", self.workflow)
        validate_job = self.workflow.split("  validate-command:\n", 1)[1].split(
            "\n  isolated-task:\n", 1
        )[0]
        task_job = self.workflow.split("  isolated-task:\n", 1)[1].split(
            "\n  report-result:\n", 1
        )[0]
        report_job = self.workflow.split("  report-result:\n", 1)[1]
        self.assertIn("      issues: read", validate_job)
        self.assertNotIn("issues: write", validate_job)
        self.assertIn("      contents: read", task_job)
        self.assertNotIn("issues:", task_job)
        self.assertNotIn("GH_TOKEN", task_job)
        self.assertIn("      issues: write", report_job)
        self.assertNotIn("contents: write", report_job)
        self.assertNotIn("actions/checkout", report_job)

    def test_task_job_uses_exact_commit_and_fixed_task_map(self):
        self.assertIn("persist-credentials: false", self.workflow)
        self.assertIn("Verify target commit belongs to main using read-only GitHub API", self.workflow)
        self.assertIn("VERIFY_TOKEN: ${{ github.token }}", self.workflow)
        self.assertIn("/compare/", self.workflow)
        self.assertIn('comparison.get("behind_by") != 0', self.workflow)
        self.assertIn('merge_base_commit.get("sha") != target', self.workflow)
        self.assertNotIn("git fetch --no-tags origin main", self.workflow)
        self.assertIn("python -m compileall -q .", self.workflow)
        self.assertIn("test_files=(tests/test_*.py)", self.workflow)
        self.assertIn('python -m unittest discover -s tests -p "$(basename "${test_file}")" -v', self.workflow)
        self.assertIn('if (( code != 0 )); then', self.workflow)
        self.assertIn("./gradlew --no-daemon test", self.workflow)
        self.assertIn("./gradlew --no-daemon assembleDebug", self.workflow)
        self.assertIn("timeout-minutes: 25", self.workflow)

    def test_report_job_treats_artifact_as_untrusted_data(self):
        self.assertIn("actions/download-artifact@", self.workflow)
        self.assertIn("os.O_NOFOLLOW", self.workflow)
        self.assertIn("stat.S_ISREG(metadata.st_mode)", self.workflow)
        self.assertIn("metadata.st_size <= 20000", self.workflow)
        self.assertIn("os.read(fd, 12000)", self.workflow)
        self.assertIn("UNTRUSTED_OUTPUT_TAIL_BEGIN", self.workflow)
        self.assertIn('result.get("body") != body', self.workflow)

    def test_no_termux_or_device_execution_is_added(self):
        self.assertNotIn("adb ", self.workflow)
        self.assertNotIn("termux", self.workflow.lower())
        self.assertNotIn("shell: bash -c", self.workflow)


if __name__ == "__main__":
    unittest.main()
