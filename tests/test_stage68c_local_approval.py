import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_approval
import bridge_local_approve
import bridge_update


class LocalApprovalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.old_update_root = bridge_update.ROOT
        self.old_approval_root = bridge_approval.ROOT
        bridge_update.ROOT = self.root
        bridge_approval.ROOT = self.root
        self.target = self.root / "agent_core.py"
        self.replacement = self.root / "replacement.py"
        self.target.write_text("VALUE = 1\n", encoding="utf-8")
        self.replacement.write_text("VALUE = 2\n", encoding="utf-8")
        self.old_hash = hashlib.sha256(self.target.read_bytes()).hexdigest()
        self.new_hash = hashlib.sha256(self.replacement.read_bytes()).hexdigest()

    def tearDown(self):
        bridge_update.ROOT = self.old_update_root
        bridge_approval.ROOT = self.old_approval_root
        self.temp.cleanup()

    def phrase(self, task="task-local", filename="agent_core.py", comment_id=12345):
        return f"APPROVE {comment_id} {task} {filename} {self.old_hash} {self.new_hash}"

    def test_candidate_symlink_is_rejected_without_reading_referent(self):
        link = self.root / "replacement-link.py"
        link.symlink_to(self.replacement)
        with self.assertRaises(OSError):
            bridge_local_approve._read_candidate(link)
        with self.assertRaises(OSError):
            bridge_local_approve.prepare_approval(
                "task-local", 12345, "agent_core.py", link, self.phrase()
            )
        self.assertFalse((self.root / bridge_approval.STORE).exists())

    @unittest.skipUnless(hasattr(__import__("os"), "mkfifo"), "FIFO tidak didukung")
    def test_candidate_fifo_is_rejected_without_blocking(self):
        import os
        fifo = self.root / "candidate.fifo"
        os.mkfifo(fifo)
        with self.assertRaises(ValueError):
            bridge_local_approve._read_candidate(fifo)

    def test_candidate_directory_is_rejected(self):
        directory = self.root / "candidate-directory"
        directory.mkdir()
        with self.assertRaises(ValueError):
            bridge_local_approve._read_candidate(directory)

    def test_target_symlink_is_rejected_without_reading_referent(self):
        import os
        saved = self.root / "saved-target.py"
        self.target.rename(saved)
        self.target.symlink_to(saved)
        with self.assertRaises(OSError):
            bridge_local_approve._read_target(self.target)
        with self.assertRaises((OSError, ValueError)):
            bridge_local_approve.prepare_approval(
                "task-local", 12345, "agent_core.py", self.replacement, self.phrase()
            )
        self.assertEqual(saved.read_text(encoding="utf-8"), "VALUE = 1\n")

    @unittest.skipUnless(hasattr(__import__("os"), "mkfifo"), "FIFO tidak didukung")
    def test_target_fifo_is_rejected_without_blocking(self):
        import os
        self.target.unlink()
        os.mkfifo(self.target)
        with self.assertRaises(ValueError):
            bridge_local_approve._read_target(self.target)
        with self.assertRaises(ValueError):
            bridge_local_approve.prepare_approval(
                "task-local", 12345, "agent_core.py", self.replacement, self.phrase()
            )

    def test_wrong_confirmation_creates_no_approval(self):
        with self.assertRaises(ValueError):
            bridge_local_approve.prepare_approval(
                "task-local", 12345, "agent_core.py", self.replacement, "yes"
            )
        self.assertFalse(bridge_approval.consume(
            "task-local", 12345, "agent_core.py", self.old_hash, self.new_hash
        ))

    def test_exact_local_confirmation_grants_one_exact_single_use_approval(self):
        result = bridge_local_approve.prepare_approval(
            "task-local", 12345, "agent_core.py", self.replacement, self.phrase()
        )
        self.assertEqual(result["old_sha256"], self.old_hash)
        self.assertEqual(result["new_sha256"], self.new_hash)
        self.assertTrue(bridge_approval.consume(
            "task-local", 12345, "agent_core.py", self.old_hash, self.new_hash
        ))
        self.assertFalse(bridge_approval.consume(
            "task-local", 12345, "agent_core.py", self.old_hash, self.new_hash
        ))

    def test_approval_cannot_be_consumed_by_a_different_github_comment(self):
        bridge_local_approve.prepare_approval(
            "task-local", 12345, "agent_core.py", self.replacement, self.phrase()
        )
        self.assertFalse(bridge_approval.consume(
            "task-local", 54321, "agent_core.py", self.old_hash, self.new_hash
        ))
        self.assertTrue(bridge_approval.consume(
            "task-local", 12345, "agent_core.py", self.old_hash, self.new_hash
        ))

    def test_approval_cannot_be_consumed_for_another_task_or_file_or_hash(self):
        bridge_local_approve.prepare_approval(
            "task-local", 12345, "agent_core.py", self.replacement, self.phrase()
        )
        self.assertFalse(bridge_approval.consume(
            "other-task", 12345, "agent_core.py", self.old_hash, self.new_hash
        ))
        self.assertFalse(bridge_approval.consume(
            "task-local", 12345, "README.md", self.old_hash, self.new_hash
        ))
        self.assertFalse(bridge_approval.consume(
            "task-local", 12345, "agent_core.py", self.old_hash, "f" * 64
        ))
        self.assertTrue(bridge_approval.consume(
            "task-local", 12345, "agent_core.py", self.old_hash, self.new_hash
        ))

    def test_local_approval_uses_directory_fd_lock_and_target_read(self):
        real_lock = bridge_update._file_lock_at
        real_read = bridge_update._read_regular_at
        with patch.object(bridge_update, "_file_lock_at", wraps=real_lock) as lock:
            with patch.object(bridge_update, "_read_regular_at", wraps=real_read) as read:
                bridge_local_approve.prepare_approval(
                    "task-local", 12345, "agent_core.py", self.replacement, self.phrase()
                )
        lock.assert_called_once()
        self.assertEqual(lock.call_args.args[1], ".agent_core.py.bridge-update.lock")
        read.assert_called_once()
        self.assertEqual(read.call_args.args[1], "agent_core.py")

    def test_target_directory_swap_after_open_does_not_change_approved_target(self):
        from contextlib import contextmanager

        moved = self.root.parent / (self.root.name + "-moved")
        real_lock = bridge_update._file_lock_at

        @contextmanager
        def swap_directory_after_fd_open(dir_fd, name):
            self.root.rename(moved)
            self.root.mkdir()
            (self.root / "agent_core.py").write_text("VALUE = 999\n", encoding="utf-8")
            with real_lock(dir_fd, name):
                yield

        with patch.object(bridge_update, "_file_lock_at", side_effect=swap_directory_after_fd_open):
            with patch.object(bridge_approval, "grant") as grant:
                result = bridge_local_approve.prepare_approval(
                    "task-local", 12345, "agent_core.py", self.replacement, self.phrase()
                )

        self.assertEqual(result["old_sha256"], self.old_hash)
        self.assertEqual(result["new_sha256"], self.new_hash)
        grant.assert_called_once_with(
            "task-local", 12345, "agent_core.py", self.old_hash, self.new_hash
        )
        self.assertEqual((moved / "agent_core.py").read_text(encoding="utf-8"), "VALUE = 1\n")
        self.assertEqual((self.root / "agent_core.py").read_text(encoding="utf-8"), "VALUE = 999\n")

    def test_confirmation_binds_old_and_new_hashes_at_prompt_time(self):
        phrase = self.phrase()
        self.target.write_text("VALUE = 9\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            bridge_local_approve.prepare_approval(
                "task-local", 12345, "agent_core.py", self.replacement, phrase
            )
        self.assertFalse((self.root / bridge_approval.STORE).exists())

    def test_cli_refuses_non_interactive_stdin(self):
        with patch("sys.stdin", io.StringIO("")), patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO):
            result = bridge_local_approve.main([
                "--task-id", "task-local",
                "--comment-id", "12345",
                "--filename", "agent_core.py",
                "--replacement", str(self.replacement),
            ])
        self.assertEqual(result, 2)
        self.assertFalse((self.root / bridge_approval.STORE).exists())

    def test_cli_accepts_exact_full_hash_phrase_from_tty(self):
        phrase = self.phrase()

        class TTYInput(io.StringIO):
            def isatty(self):
                return True

        with patch("sys.stdin", TTYInput("")), patch("builtins.input", return_value=phrase), patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO):
            result = bridge_local_approve.main([
                "--task-id", "task-local",
                "--comment-id", "12345",
                "--filename", "agent_core.py",
                "--replacement", str(self.replacement),
            ])
        self.assertEqual(result, 0)
        self.assertTrue(bridge_approval.consume(
            "task-local", 12345, "agent_core.py", self.old_hash, self.new_hash
        ))


if __name__ == "__main__":
    unittest.main()
