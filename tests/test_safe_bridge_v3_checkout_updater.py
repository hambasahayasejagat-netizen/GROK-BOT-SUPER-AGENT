"""Static safety checks for the lossless Termux checkout updater."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts" / "safe_update_bridge_v3_checkout.py"


class SafeCheckoutUpdaterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source, filename=str(SOURCE))

    def test_audits_tracked_and_untracked_paths(self):
        self.assertIn('"--porcelain=v1", "--untracked-files=all"', self.source)

    def test_never_discards_or_stashes_local_work(self):
        for forbidden in ('"reset"', '"clean"', '"stash"', '"checkout"', '"restore"'):
            self.assertNotIn(forbidden, self.source)
        self.assertIn('"merge", "--ff-only", "origin/main"', self.source)
        self.assertIn("LOCAL_MAIN_NOT_EQUAL_REMOTE_MAIN", self.source)

    def test_posts_a_verified_issue_112_report(self):
        self.assertIn("ISSUE = 112", self.source)
        self.assertIn("def github_comment", self.source)
        self.assertIn('payload.get("body") != body', self.source)
        self.assertIn('payload["user"].get("login") != OWNER', self.source)

    def test_never_uploads_local_file_contents_or_prints_tokens(self):
        self.assertNotIn("git diff", self.source)
        self.assertNotIn("read_text(", self.source)
        self.assertNotIn("print(token)", self.source)
        self.assertIn("LOCAL_CHANGES_PRESERVED=YES", self.source)


    def test_v3_termux_helpers_use_fresh_cli_credentials_not_static_tokens(self):
        self.assertIn("import bridge_v3_github_auth", self.source)
        self.assertIn("def github_comment(body):", self.source)
        self.assertIn("bridge_v3_github_auth.fresh_github_token()", self.source)
        self.assertNotIn("def load_token", self.source)
        self.assertNotIn("TOKEN_RE", self.source)
        diagnostic = (ROOT / "scripts" / "report_termux_checkout_diagnostics.py").read_text(encoding="utf-8")
        self.assertIn("import bridge_v3_github_auth", diagnostic)
        self.assertIn("bridge_v3_github_auth.fresh_github_token(no_refresh=True)", diagnostic)
        self.assertNotIn("def token_for", diagnostic)
        self.assertNotIn("TOKEN_RE", diagnostic)
        verify = (ROOT / "scripts" / "verify_bridge_v3_termux_and_report.py").read_text(encoding="utf-8")
        self.assertIn("bridge_v3_github_auth.fresh_github_token()", verify)
        self.assertNotIn("GITHUB_TOKEN_NOT_FOUND_OR_INVALID", verify)
        self.assertIn("GITHUB_ENTERPRISE_TOKEN", verify)
        self.assertIn("env.pop(key, None)", verify)

    def test_updater_requires_verified_report_for_success(self):
        self.assertIn("report_verified = False", self.source)
        self.assertIn("report_verified = True", self.source)
        self.assertIn('result == "PASS" and report_verified', self.source)

    def test_read_only_termux_diagnostic_reports_issue_112(self):
        diagnostic = (ROOT / "scripts" / "report_termux_checkout_diagnostics.py").read_text(encoding="utf-8")
        self.assertIn('MODE=READ_ONLY', diagnostic)
        self.assertIn('/issues/{ISSUE}/comments', diagnostic)
        self.assertIn('response.status != 201', diagnostic)
        self.assertIn('NO_WORKTREE_MUTATION=YES', diagnostic)
        self.assertIn('TOKEN_ACCESS_METHOD=GH_CLI_NO_REFRESH', diagnostic)
        self.assertIn('TOKEN_PRINTED=NO', diagnostic)
        self.assertIn('AUTH_STORE_CONTENT_EXPOSED=NO', diagnostic)
        self.assertIn('AUTH_STORE_MUTATED=NO', diagnostic)
        self.assertNotIn('"reset"', diagnostic)
        self.assertNotIn('"clean"', diagnostic)
        self.assertNotIn('print(token)', diagnostic)

    def test_has_one_bounded_git_subprocess_entrypoint(self):
        calls = [
            node for node in ast.walk(self.tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "run"
        ]
        self.assertGreaterEqual(len(calls), 1)
        for node in calls:
            segment = ast.get_source_segment(self.source, node)
            self.assertIn("timeout=", segment)


if __name__ == "__main__":
    unittest.main()
