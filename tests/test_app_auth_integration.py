import os
import subprocess
import stat
import sys
import unittest
from unittest.mock import patch

from dashboard_auth import make_password_hash


class FlaskDashboardAuthIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = "local-dashboard-test-password"
        verifier = make_password_hash(cls.password)
        cls.env = patch.dict(os.environ, {
            "DASHBOARD_AUTH_ENABLED": "1",
            "DASHBOARD_PASSWORD_HASH": verifier,
            "DASHBOARD_SESSION_SECRET": "integration-test-secret-" * 3,
        })
        cls.env.start()
        import app as dashboard
        cls.dashboard = dashboard
        cls.client = dashboard.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def setUp(self):
        self.client = self.dashboard.app.test_client()

    def login(self):
        return self.client.post(
            "/auth/login",
            json={"password": self.password},
            headers={"Origin": "http://127.0.0.1"},
            base_url="http://127.0.0.1",
        )

    def csrf(self):
        response = self.client.get("/auth/csrf", base_url="http://127.0.0.1")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def test_dashboard_requires_login_and_health_remains_local(self):
        self.assertEqual(self.client.get("/", base_url="http://127.0.0.1").status_code, 302)
        self.assertEqual(self.client.get("/facts", base_url="http://127.0.0.1").status_code, 401)
        self.assertEqual(self.client.get("/history", base_url="http://127.0.0.1").status_code, 401)
        self.assertEqual(self.client.get("/health", base_url="http://127.0.0.1").status_code, 200)
        self.assertEqual(self.client.get("/", base_url="http://example.com").status_code, 403)

    def test_all_mutation_routes_require_csrf(self):
        self.assertEqual(self.login().status_code, 200)
        requests = [
            ("DELETE", "/history"), ("POST", "/tasks"), ("PATCH", "/tasks/0"),
            ("PATCH", "/tasks/0/priority"), ("DELETE", "/tasks/0"),
            ("POST", "/facts"), ("DELETE", "/facts"), ("DELETE", "/facts/0"),
            ("POST", "/chat"),
        ]
        for method, path in requests:
            response = self.client.open(path, method=method, base_url="http://127.0.0.1")
            self.assertEqual(response.status_code, 403, f"{method} {path} bypassed CSRF")

    def test_valid_csrf_reaches_route_validation(self):
        self.assertEqual(self.login().status_code, 200)
        token = self.csrf()
        response = self.client.post(
            "/tasks",
            json={},
            headers={"Origin": "http://127.0.0.1", "X-CSRF-Token": token},
            base_url="http://127.0.0.1",
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn("persetujuan server-side", response.get_json()["error"])

    def test_logout_requires_csrf_and_expires_session(self):
        self.assertEqual(self.login().status_code, 200)
        denied = self.client.post(
            "/auth/logout",
            headers={"Origin": "http://127.0.0.1"},
            base_url="http://127.0.0.1",
        )
        self.assertEqual(denied.status_code, 403)
        token = self.csrf()
        accepted = self.client.post(
            "/auth/logout",
            headers={"Origin": "http://127.0.0.1", "X-CSRF-Token": token},
            base_url="http://127.0.0.1",
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(self.client.get("/facts", base_url="http://127.0.0.1").status_code, 401)

    def test_auth_is_opt_in_and_missing_secrets_fail_closed(self):
        env = os.environ.copy()
        for key in ("DASHBOARD_AUTH_ENABLED", "DASHBOARD_PASSWORD_HASH", "DASHBOARD_SESSION_SECRET"):
            env.pop(key, None)
        disabled = subprocess.run(
            [sys.executable, "-c", "import app; assert app.app.secret_key is None"],
            env=env, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(disabled.returncode, 0, disabled.stderr)

        env["DASHBOARD_AUTH_ENABLED"] = "1"
        enabled_without_secrets = subprocess.run(
            [sys.executable, "-c", "import app"],
            env=env, capture_output=True, text=True, timeout=20,
        )
        self.assertNotEqual(enabled_without_secrets.returncode, 0)
        self.assertIn("DASHBOARD_PASSWORD_HASH", enabled_without_secrets.stderr)

    def test_task_approval_is_session_bound_one_time_and_mutates_only_after_confirm(self):
        import json
        import tempfile
        from pathlib import Path
        from approval_security import ApprovalStore

        with tempfile.TemporaryDirectory() as directory:
            tasks_path = Path(directory) / "tasks.json"
            tasks_path.write_text("[]", encoding="utf-8")
            store = ApprovalStore(Path(directory) / "approvals.sqlite3", ttl_seconds=60)
            with patch.object(self.dashboard, "TASKS_FILE", tasks_path), patch.object(
                self.dashboard, "_approval_store", return_value=store
            ):
                self.assertEqual(self.login().status_code, 200)
                token = self.csrf()
                headers = {"Origin": "http://127.0.0.1", "X-CSRF-Token": token}
                payload = {"title": "Tugas yang perlu disetujui", "deadline": ""}
                legacy = self.client.post(
                    "/tasks", json=payload, headers=headers,
                    base_url="http://127.0.0.1",
                )
                self.assertEqual(legacy.status_code, 409)
                self.assertEqual(json.loads(tasks_path.read_text(encoding="utf-8")), [])
                requested = self.client.post(
                    "/approvals/tasks", json=payload, headers=headers,
                    base_url="http://127.0.0.1",
                )
                self.assertEqual(requested.status_code, 202)
                pending = requested.get_json()
                self.assertEqual(json.loads(tasks_path.read_text(encoding="utf-8")), [])

                other = self.dashboard.app.test_client()
                other_login = other.post(
                    "/auth/login", json={"password": self.password},
                    headers={"Origin": "http://127.0.0.1"},
                    base_url="http://127.0.0.1",
                )
                self.assertEqual(other_login.status_code, 200)
                other_token = other.get(
                    "/auth/csrf", base_url="http://127.0.0.1"
                ).get_json()["csrf_token"]
                other_confirm = other.post(
                    f"/approvals/tasks/{pending['operation_id']}/confirm",
                    json={"payload": payload},
                    headers={"Origin": "http://127.0.0.1", "X-CSRF-Token": other_token},
                    base_url="http://127.0.0.1",
                )
                self.assertEqual(other_confirm.status_code, 403)
                self.assertEqual(json.loads(tasks_path.read_text(encoding="utf-8")), [])

                confirmed = self.client.post(
                    f"/approvals/tasks/{pending['operation_id']}/confirm",
                    json={"payload": payload}, headers=headers,
                    base_url="http://127.0.0.1",
                )
                self.assertEqual(confirmed.status_code, 200)
                self.assertEqual(confirmed.get_json()["status"], "approved_and_saved")
                saved = json.loads(tasks_path.read_text(encoding="utf-8"))
                self.assertEqual(saved[0]["title"], payload["title"])

                replay = self.client.post(
                    f"/approvals/tasks/{pending['operation_id']}/confirm",
                    json={"payload": payload}, headers=headers,
                    base_url="http://127.0.0.1",
                )
                self.assertEqual(replay.status_code, 403)
                self.assertEqual(len(json.loads(tasks_path.read_text(encoding="utf-8"))), 1)

    def test_history_clear_requires_snapshot_bound_one_time_approval(self):
        import json
        import tempfile
        from pathlib import Path
        from approval_security import ApprovalStore

        with tempfile.TemporaryDirectory() as directory:
            memory_path = Path(directory) / "memory.json"
            initial = [
                {"role": "user", "content": "Pesan lama"},
                {"role": "assistant", "content": "Jawaban lama"},
            ]
            memory_path.write_text(json.dumps(initial), encoding="utf-8")
            store = ApprovalStore(Path(directory) / "approvals.sqlite3", ttl_seconds=60)
            with patch.object(self.dashboard, "MEMORY_FILE", memory_path), patch.object(
                self.dashboard, "_approval_store", return_value=store
            ):
                self.assertEqual(self.login().status_code, 200)
                headers = {"Origin": "http://127.0.0.1", "X-CSRF-Token": self.csrf()}

                bypass = self.client.delete(
                    "/history", headers=headers, base_url="http://127.0.0.1"
                )
                self.assertEqual(bypass.status_code, 409)
                self.assertEqual(json.loads(memory_path.read_text(encoding="utf-8")), initial)

                requested = self.client.post(
                    "/approvals/history/clear", json={}, headers=headers,
                    base_url="http://127.0.0.1",
                )
                self.assertEqual(requested.status_code, 202)
                pending = requested.get_json()
                self.assertEqual(pending["payload"]["message_count"], 2)
                self.assertEqual(json.loads(memory_path.read_text(encoding="utf-8")), initial)

                changed = initial + [{"role": "user", "content": "Pesan baru"}]
                memory_path.write_text(json.dumps(changed), encoding="utf-8")
                stale = self.client.post(
                    f"/approvals/history/clear/{pending['operation_id']}/confirm",
                    json={"payload": pending["payload"]}, headers=headers,
                    base_url="http://127.0.0.1",
                )
                self.assertEqual(stale.status_code, 409)
                self.assertEqual(json.loads(memory_path.read_text(encoding="utf-8")), changed)

                requested = self.client.post(
                    "/approvals/history/clear", json={}, headers=headers,
                    base_url="http://127.0.0.1",
                )
                pending = requested.get_json()
                confirmed = self.client.post(
                    f"/approvals/history/clear/{pending['operation_id']}/confirm",
                    json={"payload": pending["payload"]}, headers=headers,
                    base_url="http://127.0.0.1",
                )
                self.assertEqual(confirmed.status_code, 200)
                self.assertEqual(confirmed.get_json()["status"], "approved_and_cleared")
                self.assertEqual(json.loads(memory_path.read_text(encoding="utf-8")), [])
                self.assertEqual(stat.S_IMODE(memory_path.stat().st_mode), 0o600)

                # Restore the exact approved snapshot to isolate replay protection
                # from the expected stale-snapshot rejection after a successful clear.
                memory_path.write_text(json.dumps(changed), encoding="utf-8")
                replay = self.client.post(
                    f"/approvals/history/clear/{pending['operation_id']}/confirm",
                    json={"payload": pending["payload"]}, headers=headers,
                    base_url="http://127.0.0.1",
                )
                self.assertEqual(replay.status_code, 403)
                self.assertEqual(json.loads(memory_path.read_text(encoding="utf-8")), changed)

    def test_task_status_priority_delete_require_one_time_approval(self):
        import json
        import tempfile
        from pathlib import Path
        from approval_security import ApprovalStore

        with tempfile.TemporaryDirectory() as directory:
            tasks_path = Path(directory) / "tasks.json"
            initial = [{"title": "Tugas uji", "done": False, "priority": "sedang", "deadline": ""}]
            tasks_path.write_text(json.dumps(initial), encoding="utf-8")
            store = ApprovalStore(Path(directory) / "approvals.sqlite3", ttl_seconds=60)
            with patch.object(self.dashboard, "TASKS_FILE", tasks_path), patch.object(
                self.dashboard, "_approval_store", return_value=store
            ):
                self.assertEqual(self.login().status_code, 200)
                headers = {"Origin": "http://127.0.0.1", "X-CSRF-Token": self.csrf()}

                bypasses = [
                    ("PATCH", "/tasks/0", {"done": True}),
                    ("PATCH", "/tasks/0/priority", {"priority": "tinggi"}),
                    ("DELETE", "/tasks/0", None),
                ]
                for method, path, payload in bypasses:
                    response = self.client.open(
                        path, method=method, json=payload, headers=headers,
                        base_url="http://127.0.0.1",
                    )
                    self.assertEqual(response.status_code, 409)
                    self.assertEqual(json.loads(tasks_path.read_text(encoding="utf-8")), initial)

                status_request = self.client.post(
                    "/approvals/tasks/status", json={"index": 0, "done": True},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(status_request.status_code, 202)
                status_pending = status_request.get_json()
                self.assertEqual(json.loads(tasks_path.read_text(encoding="utf-8")), initial)

                changed = [dict(initial[0], title="Tugas telah berubah")]
                tasks_path.write_text(json.dumps(changed), encoding="utf-8")
                stale = self.client.post(
                    f"/approvals/tasks/status/{status_pending['operation_id']}/confirm",
                    json={"payload": status_pending["payload"]},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(stale.status_code, 409)
                self.assertEqual(json.loads(tasks_path.read_text(encoding="utf-8")), changed)

                tasks_path.write_text(json.dumps(initial), encoding="utf-8")
                status_request = self.client.post(
                    "/approvals/tasks/status", json={"index": 0, "done": True},
                    headers=headers, base_url="http://127.0.0.1",
                )
                status_pending = status_request.get_json()
                status_confirmed = self.client.post(
                    f"/approvals/tasks/status/{status_pending['operation_id']}/confirm",
                    json={"payload": status_pending["payload"]},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(status_confirmed.status_code, 200)
                self.assertTrue(json.loads(tasks_path.read_text(encoding="utf-8"))[0]["done"])

                priority_request = self.client.post(
                    "/approvals/tasks/priority", json={"index": 0, "priority": "tinggi"},
                    headers=headers, base_url="http://127.0.0.1",
                )
                priority_pending = priority_request.get_json()
                priority_confirmed = self.client.post(
                    f"/approvals/tasks/priority/{priority_pending['operation_id']}/confirm",
                    json={"payload": priority_pending["payload"]},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(priority_confirmed.status_code, 200)
                self.assertEqual(json.loads(tasks_path.read_text(encoding="utf-8"))[0]["priority"], "tinggi")

                delete_request = self.client.post(
                    "/approvals/tasks/delete", json={"index": 0},
                    headers=headers, base_url="http://127.0.0.1",
                )
                delete_pending = delete_request.get_json()
                self.assertEqual(len(json.loads(tasks_path.read_text(encoding="utf-8"))), 1)
                delete_confirmed = self.client.post(
                    f"/approvals/tasks/delete/{delete_pending['operation_id']}/confirm",
                    json={"payload": delete_pending["payload"]},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(delete_confirmed.status_code, 200)
                self.assertEqual(delete_confirmed.get_json()["status"], "approved_and_deleted")
                self.assertEqual(json.loads(tasks_path.read_text(encoding="utf-8")), [])

    def test_fact_approval_create_delete_is_session_bound_and_one_time(self):
        import json
        import tempfile
        from pathlib import Path
        from approval_security import ApprovalStore

        with tempfile.TemporaryDirectory() as directory:
            facts_path = Path(directory) / "facts.json"
            facts_path.write_text(json.dumps(["Catatan lama"]), encoding="utf-8")
            store = ApprovalStore(Path(directory) / "approvals.sqlite3", ttl_seconds=60)
            with patch.object(self.dashboard, "FACTS_FILE", facts_path), patch.object(
                self.dashboard, "_approval_store", return_value=store
            ):
                self.assertEqual(self.login().status_code, 200)
                token = self.csrf()
                headers = {"Origin": "http://127.0.0.1", "X-CSRF-Token": token}
                original = json.loads(facts_path.read_text(encoding="utf-8"))

                bypass = self.client.post(
                    "/facts", json={"fact": "Tidak boleh langsung"},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(bypass.status_code, 409)
                self.assertEqual(json.loads(facts_path.read_text(encoding="utf-8")), original)

                requested = self.client.post(
                    "/approvals/facts/create", json={"fact": "Catatan baru"},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(requested.status_code, 202)
                create_pending = requested.get_json()
                self.assertEqual(json.loads(facts_path.read_text(encoding="utf-8")), original)

                altered = self.client.post(
                    f"/approvals/facts/create/{create_pending['operation_id']}/confirm",
                    json={"payload": {"fact": "Payload diubah"}},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(altered.status_code, 403)
                self.assertEqual(json.loads(facts_path.read_text(encoding="utf-8")), original)

                created = self.client.post(
                    f"/approvals/facts/create/{create_pending['operation_id']}/confirm",
                    json={"payload": create_pending["payload"]},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(created.status_code, 200)
                self.assertEqual(created.get_json()["status"], "approved_and_saved")
                self.assertEqual(
                    json.loads(facts_path.read_text(encoding="utf-8")),
                    ["Catatan lama", "Catatan baru"],
                )

                delete_requested = self.client.post(
                    "/approvals/facts/delete", json={"index": 0},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(delete_requested.status_code, 202)
                delete_pending = delete_requested.get_json()
                self.assertEqual(
                    json.loads(facts_path.read_text(encoding="utf-8")),
                    ["Catatan lama", "Catatan baru"],
                )
                deleted = self.client.post(
                    f"/approvals/facts/delete/{delete_pending['operation_id']}/confirm",
                    json={"payload": delete_pending["payload"]},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(deleted.status_code, 200)
                self.assertEqual(deleted.get_json()["status"], "approved_and_deleted")
                self.assertEqual(
                    json.loads(facts_path.read_text(encoding="utf-8")),
                    ["Catatan baru"],
                )
                replay = self.client.post(
                    f"/approvals/facts/delete/{delete_pending['operation_id']}/confirm",
                    json={"payload": delete_pending["payload"]},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(replay.status_code, 403)
                self.assertEqual(
                    json.loads(facts_path.read_text(encoding="utf-8")),
                    ["Catatan baru"],
                )

                full_facts = [f"Fakta {index}" for index in range(100)]
                facts_path.write_text(json.dumps(full_facts), encoding="utf-8")
                capacity_request = self.client.post(
                    "/approvals/facts/create", json={"fact": "Fakta tambahan"},
                    headers=headers, base_url="http://127.0.0.1",
                )
                capacity_pending = capacity_request.get_json()
                capacity_confirm = self.client.post(
                    f"/approvals/facts/create/{capacity_pending['operation_id']}/confirm",
                    json={"payload": capacity_pending["payload"]},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(capacity_confirm.status_code, 400)
                self.assertEqual(len(json.loads(facts_path.read_text(encoding="utf-8"))), 100)

                facts_path.write_text(json.dumps(full_facts[:-1]), encoding="utf-8")
                retry = self.client.post(
                    f"/approvals/facts/create/{capacity_pending['operation_id']}/confirm",
                    json={"payload": capacity_pending["payload"]},
                    headers=headers, base_url="http://127.0.0.1",
                )
                self.assertEqual(retry.status_code, 200)
                self.assertIn("Fakta tambahan", json.loads(facts_path.read_text(encoding="utf-8")))

    def test_concurrent_fact_creation_preserves_both_approved_facts(self):
        import json
        import tempfile
        import threading
        from pathlib import Path
        from approval_security import ApprovalStore

        with tempfile.TemporaryDirectory() as directory:
            facts_path = Path(directory) / "facts.json"
            facts_path.write_text("[]", encoding="utf-8")
            store = ApprovalStore(Path(directory) / "approvals.sqlite3", ttl_seconds=60)
            session_id = "shared-concurrent-facts-session-id-0123456789"
            pending = [
                store.create(session_id, "fact.create", {"fact": fact})
                for fact in ("Catatan bersamaan A", "Catatan bersamaan B")
            ]
            barrier = threading.Barrier(2)
            outcomes = []

            def confirm(item):
                client = self.dashboard.app.test_client()
                login = client.post(
                    "/auth/login", json={"password": self.password},
                    headers={"Origin": "http://127.0.0.1"},
                    base_url="http://127.0.0.1",
                )
                if login.status_code != 200:
                    outcomes.append(login.status_code)
                    return
                token = client.get("/auth/csrf", base_url="http://127.0.0.1").get_json()["csrf_token"]
                barrier.wait(timeout=10)
                response = client.post(
                    f"/approvals/facts/create/{item['operation_id']}/confirm",
                    json={"payload": item["payload"]},
                    headers={"Origin": "http://127.0.0.1", "X-CSRF-Token": token},
                    base_url="http://127.0.0.1",
                )
                outcomes.append(response.status_code)

            with patch.object(self.dashboard, "FACTS_FILE", facts_path), patch.object(
                self.dashboard, "_approval_store", return_value=store
            ), patch.object(self.dashboard, "_approval_session_id", return_value=session_id):
                threads = [threading.Thread(target=confirm, args=(item,)) for item in pending]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(timeout=15)
                self.assertTrue(all(not thread.is_alive() for thread in threads))
                self.assertEqual(sorted(outcomes), [200, 200])
                self.assertCountEqual(
                    json.loads(facts_path.read_text(encoding="utf-8")),
                    ["Catatan bersamaan A", "Catatan bersamaan B"],
                )

    def test_concurrent_chat_exchanges_are_appended_without_lost_updates(self):
        import json
        import tempfile
        import threading
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            memory_path = Path(directory) / "memory.json"
            memory_path.write_text(
                json.dumps([{"role": "user", "content": "Pesan awal"}]),
                encoding="utf-8",
            )
            barrier = threading.Barrier(2)
            errors = []

            def append_exchange(user_message, assistant_reply):
                try:
                    barrier.wait(timeout=10)
                    self.dashboard.append_chat_exchange(user_message, assistant_reply)
                except Exception as exc:
                    errors.append(exc)

            threads = [
                threading.Thread(
                    target=append_exchange,
                    args=("Pesan A", "Jawaban A"),
                ),
                threading.Thread(
                    target=append_exchange,
                    args=("Pesan B", "Jawaban B"),
                ),
            ]
            with patch.object(self.dashboard, "MEMORY_FILE", memory_path):
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(timeout=15)

            self.assertTrue(all(not thread.is_alive() for thread in threads))
            self.assertEqual(errors, [])
            saved = json.loads(memory_path.read_text(encoding="utf-8"))
            self.assertEqual(saved[0], {"role": "user", "content": "Pesan awal"})
            self.assertCountEqual(
                [item["content"] for item in saved[1:]],
                ["Pesan A", "Jawaban A", "Pesan B", "Jawaban B"],
            )
            self.assertEqual(len(saved), 5)

    def test_frontend_hides_logout_when_auth_is_disabled(self):
        env = os.environ.copy()
        for key in ("DASHBOARD_AUTH_ENABLED", "DASHBOARD_PASSWORD_HASH", "DASHBOARD_SESSION_SECRET"):
            env.pop(key, None)
        script = (
            "import app; "
            "client = app.app.test_client(); "
            "response = client.get('/', base_url='http://127.0.0.1'); "
            "assert response.status_code == 200; "
            "page = response.get_data(as_text=True); "
            "assert 'const dashboardAuthEnabled = false;' in page; "
            "assert ('id=' + chr(34) + 'logout' + chr(34)) not in page; "
            "assert 'Hapus Semua Catatan' in page"
        )
        result = subprocess.run(
            [sys.executable, "-c", script],
            env=env, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


    def test_frontend_enables_csrf_bootstrap_when_auth_is_enabled(self):
        self.assertTrue(self.dashboard.app.config["DASHBOARD_AUTH_ENABLED"])
        self.assertEqual(self.login().status_code, 200)
        response = self.client.get("/", base_url="http://127.0.0.1")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("const dashboardAuthEnabled = true;", page)
        self.assertIn("X-CSRF-Token", page)
        self.assertIn("async function logoutDashboard", page)
        self.assertNotIn("Hapus Semua Catatan", page)
        self.assertIn('id="logout"', page)


    def test_concurrent_task_creation_cannot_exceed_capacity(self):
        import json
        import tempfile
        import threading
        from pathlib import Path
        from approval_security import ApprovalStore

        with tempfile.TemporaryDirectory() as directory:
            tasks_path = Path(directory) / "tasks.json"
            initial = [
                {"title": f"Task {index}", "done": False, "priority": "sedang", "deadline": ""}
                for index in range(199)
            ]
            tasks_path.write_text(json.dumps(initial), encoding="utf-8")
            store = ApprovalStore(Path(directory) / "approvals.sqlite3", ttl_seconds=60)
            session_id = "shared-concurrent-test-session-id-0123456789"
            pending = [
                store.create(session_id, "task.create", {"title": title, "deadline": ""})
                for title in ("Concurrent A", "Concurrent B")
            ]
            barrier = threading.Barrier(2)
            outcomes = []
            outcomes_lock = threading.Lock()

            def confirm(item):
                client = self.dashboard.app.test_client()
                login = client.post(
                    "/auth/login", json={"password": self.password},
                    headers={"Origin": "http://127.0.0.1"},
                    base_url="http://127.0.0.1",
                )
                if login.status_code != 200:
                    return login.status_code
                token = client.get(
                    "/auth/csrf", base_url="http://127.0.0.1"
                ).get_json()["csrf_token"]
                barrier.wait(timeout=10)
                response = client.post(
                    f"/approvals/tasks/{item['operation_id']}/confirm",
                    json={"payload": item["payload"]},
                    headers={"Origin": "http://127.0.0.1", "X-CSRF-Token": token},
                    base_url="http://127.0.0.1",
                )
                with outcomes_lock:
                    outcomes.append(response.status_code)
                return response.status_code

            with patch.object(self.dashboard, "TASKS_FILE", tasks_path), patch.object(
                self.dashboard, "_approval_store", return_value=store
            ), patch.object(self.dashboard, "_approval_session_id", return_value=session_id):
                threads = [threading.Thread(target=confirm, args=(item,)) for item in pending]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(timeout=15)
                self.assertTrue(all(not thread.is_alive() for thread in threads))
                # Both requests are submitted simultaneously; only one can use slot 200.
                self.assertEqual(len(json.loads(tasks_path.read_text(encoding="utf-8"))), 200)
                self.assertEqual(sorted(outcomes), [200, 400])


if __name__ == "__main__":
    unittest.main()
