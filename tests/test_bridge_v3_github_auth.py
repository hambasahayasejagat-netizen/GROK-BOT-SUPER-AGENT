"""Tests for fresh GitHub CLI credentials and secure keyring enforcement."""
import json
import unittest
from types import SimpleNamespace

import bridge_v3_github_auth


def secure_status():
    return json.dumps({
        "hosts": {
            "github.com": [{
                "active": True,
                "state": "success",
                "tokenSource": "keyring",
                "login": "owner-account",
                "refreshable": True,
            }]
        }
    })


class FreshGitHubTokenTests(unittest.TestCase):
    def test_requests_a_new_securely_stored_token_for_each_invocation(self):
        calls = []
        tokens = ["gho_" + "a" * 24, "gho_" + "b" * 24]

        def run(args, **kwargs):
            calls.append((args, kwargs))
            if args[1:3] == ["auth", "status"]:
                return SimpleNamespace(returncode=0, stdout=secure_status())
            index = sum(1 for call, _ in calls if call[1:3] == ["auth", "token"]) - 1
            return SimpleNamespace(returncode=0, stdout=tokens[index] + "\n")

        first = bridge_v3_github_auth.fresh_github_token(
            run=run, which=lambda name: "/usr/bin/gh", environ={"HOME": "/tmp"}
        )
        second = bridge_v3_github_auth.fresh_github_token(
            run=run, which=lambda name: "/usr/bin/gh", environ={"HOME": "/tmp"}
        )
        self.assertEqual((first, second), tuple(tokens))
        self.assertEqual(len(calls), 4)
        self.assertEqual(
            calls[0][0],
            ["/usr/bin/gh", "auth", "status", "--json", "hosts",
             "--hostname", "github.com", "--active"],
        )
        self.assertEqual(
            calls[1][0],
            ["/usr/bin/gh", "auth", "token", "--hostname", "github.com", "--user", "owner-account"],
        )
        self.assertTrue(all("timeout" not in kwargs for _, kwargs in calls))

    def test_no_refresh_option_uses_read_only_cli_commands(self):
        calls = []

        def run(args, **kwargs):
            calls.append(args)
            output = secure_status() if args[1:3] == ["auth", "status"] else "gho_" + "a" * 24
            return SimpleNamespace(returncode=0, stdout=output)

        token = bridge_v3_github_auth.fresh_github_token(
            run=run, which=lambda name: "gh", environ={"HOME": "/tmp"},
            no_refresh=True,
        )
        self.assertEqual(token, "gho_" + "a" * 24)
        self.assertEqual(
            calls[0],
            ["gh", "auth", "status", "--json", "hosts",
             "--hostname", "github.com", "--active", "--no-refresh"],
        )
        self.assertEqual(
            calls[1],
            ["gh", "auth", "token", "--hostname", "github.com",
             "--user", "owner-account", "--no-refresh"],
        )

    def test_removes_token_environment_overrides_for_both_cli_commands(self):
        captured = []

        def run(args, **kwargs):
            captured.append(kwargs["env"])
            output = secure_status() if args[1:3] == ["auth", "status"] else "gho_" + "c" * 24
            return SimpleNamespace(returncode=0, stdout=output)

        bridge_v3_github_auth.fresh_github_token(
            run=run,
            which=lambda name: "gh",
            environ={
                "HOME": "/data/data/com.termux/files/home",
                "GH_CONFIG_DIR": "/safe/gh-config",
                "DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/dbus-test",
                "GNOME_KEYRING_CONTROL": "/tmp/keyring-test",
                "GH_TOKEN": "must-not-be-forwarded",
                "GITHUB_TOKEN": "must-not-be-forwarded",
                "GH_ENTERPRISE_TOKEN": "must-not-be-forwarded",
                "GITHUB_ENTERPRISE_TOKEN": "must-not-be-forwarded",
                "GH_HOST": "attacker.invalid",
                "GROQ_API_KEY": "must-not-be-forwarded",
                "BRAVE_SEARCH_API_KEY": "must-not-be-forwarded",
                "UNRELATED_SECRET": "must-not-be-forwarded",
            },
        )
        self.assertEqual(len(captured), 2)
        for env in captured:
            self.assertEqual(env["GH_CONFIG_DIR"], "/safe/gh-config")
            self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/tmp/dbus-test")
            self.assertEqual(env["GNOME_KEYRING_CONTROL"], "/tmp/keyring-test")
            for key in (
                "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
                "GITHUB_ENTERPRISE_TOKEN", "GH_HOST", "GROQ_API_KEY",
                "BRAVE_SEARCH_API_KEY", "UNRELATED_SECRET",
            ):
                self.assertNotIn(key, env)
            self.assertEqual(env["GH_PROMPT_DISABLED"], "1")

    def test_rejects_plaintext_config_fallback_before_reading_token(self):
        calls = []

        def run(args, **kwargs):
            calls.append(args)
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({
                    "hosts": {
                        "github.com": [{
                            "active": True,
                            "state": "success",
                            "tokenSource": "/data/data/com.termux/files/home/.config/gh/hosts.yml",
                            "login": "owner-account",
                        }]
                    }
                }),
            )

        with self.assertRaisesRegex(RuntimeError, "GITHUB_CLI_TOKEN_SOURCE_NOT_KEYRING"):
            bridge_v3_github_auth.fresh_github_token(
                run=run, which=lambda name: "gh", environ={"HOME": "/tmp"}
            )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1:3], ["auth", "status"])

    def test_rejects_keyring_source_when_auth_status_is_not_successful(self):
        def run(args, **kwargs):
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({
                    "hosts": {
                        "github.com": [{
                            "active": True,
                            "state": "error",
                            "tokenSource": "keyring",
                            "login": "owner-account",
                        }]
                    }
                }),
            )

        with self.assertRaisesRegex(RuntimeError, "GITHUB_CLI_AUTH_STATE_NOT_SUCCESS"):
            bridge_v3_github_auth.fresh_github_token(
                run=run, which=lambda name: "gh", environ={"HOME": "/tmp"}
            )

    def test_fails_closed_when_cli_is_missing_or_secure_status_fails(self):
        with self.assertRaisesRegex(RuntimeError, "GITHUB_CLI_NOT_AVAILABLE"):
            bridge_v3_github_auth.fresh_github_token(which=lambda name: None)
        with self.assertRaisesRegex(RuntimeError, "GITHUB_CLI_SECURE_STORAGE_STATUS_FAILED"):
            bridge_v3_github_auth.fresh_github_token(
                which=lambda name: "gh",
                run=lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout=""),
            )
        with self.assertRaisesRegex(RuntimeError, "GITHUB_CLI_SECURE_STORAGE_STATUS_INVALID"):
            bridge_v3_github_auth.fresh_github_token(
                which=lambda name: "gh",
                run=lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="not-json"),
            )

    def test_rejects_non_cli_token_families_and_malformed_output(self):
        rejected = (
            "ghu_" + "d" * 24,
            "ghs_" + "e" * 24,
            "ghr_" + "f" * 24,
            "ghu_" + "d" * 24 + "\nextra",
            "gho_" + "a" * 19,
            "ghp_" + "b" * 24,
            "github_pat_" + "c" * 30,
            "not-a-token",
        )
        for output in rejected:
            with self.subTest(output_prefix=output[:4]):
                calls = 0

                def run(args, **kwargs):
                    nonlocal calls
                    calls += 1
                    return SimpleNamespace(
                        returncode=0,
                        stdout=secure_status() if args[1:3] == ["auth", "status"] else output,
                    )

                with self.assertRaisesRegex(RuntimeError, "GITHUB_CLI_TOKEN_OUTPUT_INVALID"):
                    bridge_v3_github_auth.fresh_github_token(
                        which=lambda name: "gh", run=run
                    )
                self.assertEqual(calls, 2)


    def test_rejects_keyring_token_that_is_not_refreshable(self):
        calls = []

        def run(args, **kwargs):
            calls.append(args)
            payload = json.loads(secure_status())
            payload["hosts"]["github.com"][0]["refreshable"] = False
            return SimpleNamespace(returncode=0, stdout=json.dumps(payload))

        with self.assertRaisesRegex(RuntimeError, "GITHUB_CLI_TOKEN_NOT_REFRESHABLE"):
            bridge_v3_github_auth.fresh_github_token(
                which=lambda name: "gh", run=run
            )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1:3], ["auth", "status"])


if __name__ == "__main__":
    unittest.main()
