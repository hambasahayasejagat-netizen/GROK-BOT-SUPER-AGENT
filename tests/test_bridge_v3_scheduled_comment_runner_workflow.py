import unittest
from pathlib import Path


class BridgeV3ScheduledCommentRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = Path(
            ".github/workflows/bridge-v3-scheduled-comment-task-runner.yml"
        ).read_text(encoding="utf-8")

    def test_only_scoped_push_schedule_owner_comment_and_manual_triggers_exist(self):
        self.assertIn("  workflow_dispatch:" + chr(10), self.workflow)
        self.assertIn("  push:" + chr(10) + "    paths:" + chr(10) + '      - ".bridge-v3/trigger.txt"', self.workflow)
        self.assertIn('    - cron: "3/5 * * * *"', self.workflow)
        self.assertIn("  issue_comment:" + chr(10) + "    types: [created]", self.workflow)
        self.assertIn('/issues/112/comments?per_page=100', self.workflow)
        self.assertIn('comment.get("user", {}).get("login") != "hambasahayasejagat-netizen"', self.workflow)

    def test_issue_comment_events_are_gated_to_owner_on_issue_112(self):
        validate = self.workflow.split("  validate-command:\n", 1)[1].split(
            "\n  isolated-task:\n", 1
        )[0]
        expected = "if: ${{ github.event_name != 'issue_comment' || (github.event.issue.number == 112 && github.event.comment.user.login == 'hambasahayasejagat-netizen') }}"
        self.assertIn(expected, validate)
        self.assertIn("  schedule:", self.workflow)
        self.assertIn("  workflow_dispatch:", self.workflow)
        self.assertIn('      - ".bridge-v3/trigger.txt"', self.workflow)

    def test_owner_command_is_polled_and_strictly_validated(self):
        for expected in (
            "/issues/112/comments?per_page=100&sort=created&direction=desc",
            "for comment in comments:",
            'comment.get("user", {}).get("login") != "hambasahayasejagat-netizen"',
            'body.startswith("GROK-CMD: ")',
            'object_pairs_hook=reject_duplicate_keys',
            'parse_constant=reject_constant',
            '{"action", "id", "ref", "target_sha", "task"}',
            '"python_syntax", "python_tests", "gradle_test", "gradle_debug_assemble"',
            'payload.get("ref") != "main"',
            'not isinstance(task, str) or task not in',
            're.fullmatch(r"[A-Za-z0-9_-]{1,100}", task_id)',
            're.fullmatch(r"[0-9a-f]{40}", target_sha)',
            'processed.add(match.group(1))',
            'author not in {"hambasahayasejagat-netizen", "github-actions[bot]"}',
            'Only trusted bridge reports may mark an owner command processed.',
            "from urllib.parse import parse_qs, urlsplit",
            "class RejectRedirect(urllib.request.HTTPRedirectHandler):",
            "GitHub comments pagination URL rejected",
            "GitHub comments next-page URL rejected",
            "parts.hostname != \"api.github.com\"",
            "next_parts.hostname != \"api.github.com\"",
            "page_number + 1",
            "GitHub comments pagination exceeds safety bound",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, self.workflow)

    def test_schedule_runs_autonomous_read_only_fallback_without_owner_input(self):
        self.assertIn('prefix = {"schedule": "scheduled", "workflow_dispatch": "manual", "push": "push"}[event_name]', self.workflow)
        self.assertIn('task_id = prefix + "-" + os.environ["GITHUB_RUN_ID"]', self.workflow)
        self.assertIn('target_sha = os.environ["GITHUB_SHA"]', self.workflow)
        self.assertIn('output.write("task=python_tests\\n")', self.workflow)
        self.assertIn('"schedule": "SCHEDULED"', self.workflow)
        self.assertIn('output.write("source_comment_id=" + source_marker + "\\n")', self.workflow)
        self.assertIn('source_id not in {"SCHEDULED", "MANUAL", "PUSH"}', self.workflow)
        self.assertIn('TASK_JOB_RESULT', self.workflow)

    def test_push_fallback_is_scoped_to_fixed_read_only_diagnostic_task(self):
        self.assertIn('      - ".bridge-v3/trigger.txt"', self.workflow)
        self.assertIn('event_name in {"schedule", "workflow_dispatch", "push"}', self.workflow)
        self.assertIn('"push": "push"', self.workflow)
        self.assertIn('"push": "PUSH"', self.workflow)
        self.assertIn('output.write("task=python_tests\\n")', self.workflow)
        self.assertIn('source_id not in {"SCHEDULED", "MANUAL", "PUSH"}', self.workflow)

    def test_fallback_is_limited_to_schedule_manual_push_and_ordinary_comments_are_ignored(self):
        self.assertIn("found = False", self.workflow)
        self.assertIn('if not found and event_name in {"schedule", "workflow_dispatch", "push"}:', self.workflow)
        self.assertNotIn('elif event_name in {"schedule", "workflow_dispatch", "push"}:', self.workflow)
        self.assertIn('print("NO_VALID_OWNER_COMMAND=YES")', self.workflow)
        self.assertIn('elif not found:', self.workflow)
        self.assertLess(
            self.workflow.index("found = False"),
            self.workflow.index('if not found and event_name in {"schedule", "workflow_dispatch", "push"}:'),
        )

    def test_inline_validation_python_is_syntactically_valid(self):
        marker = "          python - <<'PY'\n"
        self.assertIn(marker, self.workflow)
        script_block = self.workflow.split(marker, 1)[1].split("\n          PY", 1)[0]
        script = "\n".join(
            line[10:] if line.startswith("          ") else line
            for line in script_block.splitlines()
        )
        compile(script, "<scheduled-runner-validation>", "exec")

    def test_permissions_are_isolated_by_job(self):
        validate = self.workflow.split("  validate-command:\n", 1)[1].split(
            "\n  isolated-task:\n", 1
        )[0]
        task = self.workflow.split("  isolated-task:\n", 1)[1].split(
            "\n  report-result:\n", 1
        )[0]
        report = self.workflow.split("  report-result:\n", 1)[1]
        self.assertIn("      issues: read", validate)
        self.assertIn("      contents: read", task)
        self.assertNotIn("issues: write", task)
        self.assertNotIn("GH_TOKEN", task)
        self.assertIn("      issues: write", report)
        self.assertNotIn("contents: write", report)
        self.assertNotIn("actions/checkout", report)

    def test_task_is_pinned_to_an_ancestor_of_main(self):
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

    def test_target_commit_is_verified_before_any_dependency_installation(self):
        verify = self.workflow.index("      - name: Verify target commit belongs to main")
        checkout = self.workflow.index("      - name: Checkout exact target commit")
        setup_python = self.workflow.index("      - name: Set up Python")
        install_system = self.workflow.index("      - name: Install Pillow native build dependencies")
        install_python = self.workflow.index("      - name: Install pinned Python dependencies")
        self.assertLess(checkout, verify)
        self.assertLess(verify, setup_python)
        self.assertLess(verify, install_system)
        self.assertLess(verify, install_python)

    def test_artifact_is_bounded_and_untrusted(self):
        self.assertIn("os.O_NOFOLLOW", self.workflow)
        self.assertIn("stat.S_ISREG(metadata.st_mode)", self.workflow)
        self.assertIn("metadata.st_size <= 20000", self.workflow)
        self.assertIn("os.read(fd, 12000)", self.workflow)
        self.assertIn("UNTRUSTED_OUTPUT_TAIL_BEGIN", self.workflow)
        self.assertIn('result.get("body") != body', self.workflow)

    def test_no_device_or_termux_execution(self):
        self.assertNotIn("adb ", self.workflow)
        self.assertNotIn("termux", self.workflow.lower())


if __name__ == "__main__":
    unittest.main()
