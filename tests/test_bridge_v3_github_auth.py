"""Tests for fresh, non-cached GitHub CLI authentication."""
import unittest
from types import SimpleNamespace

import bridge_v3_github_auth


class FreshGitHubTokenTests(unittest.TestCase):
    def test_requests_a_new_token_from_cli_for_each_invocation(self):
        calls = []
        tokens = ["gho_a", "gho_b"]

        def run(args, **kwargs):
            calls.append((args, kwargs))
            return SimpleNamespace(returncode=0, stdout=tokens[len(calls) - 1] + "\n")

        first = bridge_v3_github_auth.fresh_github_token(
            run=run, which=lambda name: "/usr/bin/gh", environ={"HOME": "/tmp"}
        )
        second = bridge_v3_github_auth.fresh_github_token(
            run=run, which=lambda name: "/usr/bin/gh", environ={"HOME": "/tmp"}
        )
        self.assertEqual((first, second), tuple(tokens))
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], ["/usr/bin/gh", "auth", "token", "--hostname", "github.com"])
        self.assertNotIn("timeout", calls[0][1])

    def test_removes_token_environment_overrides_but_keeps_cli_config_context(self):
        captured = {}

        def run(args, **kwargs):
            captured.update(kwargs["env"])
            return SimpleNamespace(returncode=0, stdout="gho_" + "c" * 24)

        bridge_v3_github_auth.fresh_github_token(
            run=run,
            which=lambda name: "gh",
            environ={
                "HOME": "/data/data/com.termux/files/home",
                "GH_CONFIG_DIR": "/safe/gh-config",
                "GH_TOKEN": "must-not-be-forwarded",
                "GITHUB_TOKEN": "must-not-be-forwarded",
                "GH_ENTERPRISE_TOKEN": "must-not-be-forwarded",
                "GH_HOST": "attacker.invalid",
            },
        )
        self.assertEqual(captured["GH_CONFIG_DIR"], "/safe/gh-config")
        for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GH_HOST"):
            self.assertNotIn(key, captured)

    def test_fails_closed_when_cli_is_missing_or_refresh_fails(self):
        with self.assertRaisesRegex(RuntimeError, "GITHUB_CLI_NOT_AVAILABLE"):
            bridge_v3_github_auth.fresh_github_token(which=lambda name: None)
        with self.assertRaisesRegex(RuntimeError, "GITHUB_CLI_TOKEN_REFRESH_FAILED"):
            bridge_v3_github_auth.fresh_github_token(
                which=lambda name: "gh",
                run=lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout="secret-token"),
            )

    def test_rejects_non_cli_token_families_and_malformed_output(self):
        rejected = (
            "ghu_" + "d" * 24,       # GitHub App user token: expires after 8 hours
            "ghs_" + "e" * 24,       # GitHub App installation token: expires after 1 hour
            "ghr_" + "f" * 24,       # GitHub App refresh token, not an API bearer token
            "ghu_" + "d" * 24 + "\nextra",
            "not-a-token",
        )
        for output in rejected:
            with self.subTest(output_prefix=output[:4]):
                with self.assertRaisesRegex(RuntimeError, "GITHUB_CLI_TOKEN_OUTPUT_INVALID"):
                    bridge_v3_github_auth.fresh_github_token(
                        which=lambda name: "gh",
                        run=lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=output),
                    )


if __name__ == "__main__":
    unittest.main()
