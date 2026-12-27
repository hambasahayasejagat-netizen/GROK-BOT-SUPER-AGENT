"""Static regression guards for the Termux sidecar bootstrap."""
import ast
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts import bootstrap_bridge_v3_sidecar as bootstrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts" / "bootstrap_bridge_v3_sidecar.py"


class BridgeV3SidecarBootstrapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source, filename=str(SOURCE))

    def test_source_root_remote_must_match_exact_github_repository(self):
        accepted = (
            "https://github.com/" + bootstrap.REPO,
            "https://github.com/" + bootstrap.REPO + ".git",
            "ssh://git@github.com/" + bootstrap.REPO,
            "ssh://git@github.com/" + bootstrap.REPO + ".git",
            "git@github.com:" + bootstrap.REPO,
            "git@github.com:" + bootstrap.REPO + ".git",
        )
        for remote_url in accepted:
            with self.subTest(remote_url=remote_url):
                self.assertTrue(bootstrap.is_expected_remote(remote_url))

        malicious = "https://attacker.invalid/" + bootstrap.REPO + ".git.evil"
        self.assertFalse(bootstrap.is_expected_remote(malicious))
        self.assertFalse(bootstrap.is_expected_remote(
            "https://github.com/" + bootstrap.REPO + ".attacker"
        ))

    def test_validate_source_root_rejects_remote_that_only_contains_repo_name(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / ".git").mkdir()
            fake = SimpleNamespace(
                returncode=0,
                stdout="https://attacker.invalid/" + bootstrap.REPO + ".git.evil\n",
                stderr="",
            )
            with patch.object(bootstrap, "run", return_value=fake):
                with self.assertRaises(bootstrap.BootstrapError) as raised:
                    bootstrap.validate_source_root(root)
            self.assertEqual(str(raised.exception), "SOURCE_GIT_REMOTE_MISMATCH")

    def test_activator_remote_validator_accepts_only_canonical_repo_urls(self):
        from scripts import activate_bridge_v3_sidecar as activator
        accepted = (
            "https://github.com/" + activator.REPO,
            "https://github.com/" + activator.REPO + ".git",
            "ssh://git@github.com/" + activator.REPO,
            "ssh://git@github.com/" + activator.REPO + ".git",
            "git@github.com:" + activator.REPO,
            "git@github.com:" + activator.REPO + ".git",
        )
        for remote_url in accepted:
            with self.subTest(remote_url=remote_url):
                self.assertTrue(activator.is_expected_remote(remote_url))
        rejected = (
            "https://attacker.invalid/" + activator.REPO + ".git.evil",
            "https://github.com/" + activator.REPO + ".attacker",
            "git@github.com:attacker/" + activator.REPO,
            "https://github.com/" + activator.REPO + ".git/extra",
        )
        for remote_url in rejected:
            with self.subTest(remote_url=remote_url):
                self.assertFalse(activator.is_expected_remote(remote_url))

    def test_clone_is_new_main_sidecar_and_never_reuses_existing_path(self):
        self.assertIn('target.mkdir(mode=0o700, parents=False, exist_ok=False)', self.source)
        self.assertIn('"clone", "--branch", "main", "--single-branch"', self.source)
        self.assertIn('"credential.helper=!gh auth git-credential"', self.source)
        self.assertIn("bridge_v3_github_auth.fresh_github_token(no_refresh=True)", self.source)
        self.assertIn('env=clone_environment(), timeout=300', self.source)
        self.assertIn('raise BootstrapError("SIDECAR_PATH_ALREADY_EXISTS")', self.source)
        self.assertIn('EXPECTED_INTEGRATION', self.source)


    def test_partial_sidecar_is_marked_as_created_before_clone_can_fail(self):
        self.assertIn("def clone_sidecar(target, *, on_created=None):", self.source)
        mkdir = self.source.index(
            "target.mkdir(mode=0o700, parents=False, exist_ok=False)"
        )
        callback = self.source.index("        on_created()", mkdir)
        clone = self.source.index('    result = run(', callback)
        self.assertLess(mkdir, callback)
        self.assertLess(callback, clone)
        self.assertIn(
            "        def mark_target_created():\n"
            "            nonlocal target_created\n"
            "            target_created = True\n",
            self.source,
        )
        self.assertIn(
            "commit = clone_sidecar(target, on_created=mark_target_created)",
            self.source,
        )
        self.assertIn(
            'reason = "SIDECAR_RETAINED_FOR_DIAGNOSTICS;" + reason',
            self.source,
        )


    def test_clone_failure_invokes_creation_callback_and_retains_partial_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "sidecar"
            callback_observations = []
            failure = SimpleNamespace(returncode=1, stdout="", stderr="")
            with patch.object(
                bootstrap.bridge_v3_github_auth, "fresh_github_token",
                return_value="gho_" + "x" * 24,
            ), patch.object(bootstrap, "run", return_value=failure):
                with self.assertRaises(bootstrap.BootstrapError) as raised:
                    bootstrap.clone_sidecar(
                        target,
                        on_created=lambda: callback_observations.append(target.is_dir()),
                    )
            self.assertEqual(callback_observations, [True])
            self.assertTrue(target.is_dir())
            self.assertEqual(str(raised.exception), "GIT_CLONE_FAILED")

    def test_original_checkout_is_workspace_only_and_not_mutated(self):
        self.assertIn('env["BRIDGE_WORKSPACE_ROOT"] = str(source_root)', self.source)
        self.assertIn('"EXISTING_CHECKOUT_MODIFIED=NO"', self.source)
        self.assertIn('"BRIDGE_V2_OR_LAUNCHER_TOUCHED=NO"', self.source)
        self.assertNotIn('["git", "reset"', self.source)
        self.assertNotIn('["git", "stash"', self.source)
        self.assertNotIn('["git", "clean"', self.source)

    def test_reports_only_metadata_and_never_prints_token_or_process_output(self):
        self.assertIn('f"/repos/{REPO}/issues/{ISSUE}/comments"', self.source)
        self.assertIn('"ISSUE_112_REPORT="', self.source)
        self.assertNotIn('print(token)', self.source)
        self.assertNotIn('print(activation.stdout', self.source)
        self.assertNotIn('print(activation.stderr', self.source)

    def test_bootstrap_uses_fresh_cli_credentials_not_static_token(self):
        self.assertIn("import bridge_v3_github_auth", self.source)
        self.assertIn("def post_report(body):", self.source)
        self.assertIn("bridge_v3_github_auth.fresh_github_token()", self.source)
        self.assertNotIn("def load_token", self.source)
        self.assertNotIn("GITHUB_TOKEN_NOT_FOUND_OR_INVALID", self.source)
        self.assertNotIn('env["GITHUB_TOKEN"]', self.source)

    def test_activator_environment_strips_bearer_token_overrides(self):
        with patch.dict(bootstrap.os.environ, {
            "PATH": "/bin",
            "HOME": "/home/test",
            "GH_CONFIG_DIR": "/private/gh",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/dbus",
            "GH_TOKEN": "must-not-copy",
            "GITHUB_TOKEN": "must-not-copy",
            "GH_ENTERPRISE_TOKEN": "must-not-copy",
            "GH_HOST": "must-not-copy",
        }, clear=True):
            env = bootstrap.activator_environment(ROOT)
        self.assertEqual(env["GH_CONFIG_DIR"], "/private/gh")
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/tmp/dbus")
        self.assertEqual(env["BRIDGE_WORKSPACE_ROOT"], str(ROOT))
        self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")
        for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GH_HOST"):
            self.assertNotIn(key, env)

    def test_no_shell_execution_or_arbitrary_command_input(self):
        forbidden = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else ""
                if name in {"system", "popen"}:
                    forbidden.append(name)
                if name == "run":
                    for keyword in node.keywords:
                        if keyword.arg == "shell" and isinstance(keyword.value, ast.Constant) and keyword.value.value is True:
                            forbidden.append("shell=True")
        self.assertEqual(forbidden, [])
        self.assertIn('"activate_bridge_v3_sidecar.py"', self.source)


if __name__ == "__main__":
    unittest.main()
