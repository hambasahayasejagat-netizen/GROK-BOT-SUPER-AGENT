import json
import os
import tempfile
import unittest
from pathlib import Path

import bridge_v3_health


class BridgeV3HealthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "health.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_round_trip_and_private_mode(self):
        bridge_v3_health.write_snapshot(
            self.path, state="HEALTHY", poll_ok=True,
            last_comment_id=123, now=1000
        )
        data = bridge_v3_health.read_snapshot(self.path)
        self.assertEqual(data["last_comment_id"], 123)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)


    def test_health_view_rejects_oversized_integer_time_arguments(self):
        snapshot = {
            "updated_epoch": 1000,
            "state": "HEALTHY",
            "poll_ok": True,
            "last_error": None,
            "last_comment_id": 1,
        }
        with self.assertRaises(ValueError):
            bridge_v3_health.health_view(snapshot, stale_after=10 ** 1000)
        with self.assertRaises(ValueError):
            bridge_v3_health.health_view(snapshot, now=10 ** 1000)

    def test_stale_snapshot_is_not_reported_healthy(self):
        data = {
            "schema": 1, "state": "HEALTHY",
            "updated_at": "1970-01-01T00:16:40+00:00",
            "updated_epoch": 1000, "poll_ok": True,
            "last_error": None, "last_comment_id": 1,
        }
        self.assertEqual(
            bridge_v3_health.health_view(data, now=1201)["status"], "STALE"
        )

    def test_failed_poll_is_degraded(self):
        data = bridge_v3_health.write_snapshot(
            self.path, state="DEGRADED", poll_ok=False,
            last_error="NETWORK_TIMEOUT", now=1000
        )
        self.assertEqual(
            bridge_v3_health.health_view(data, now=1010)["status"], "DEGRADED"
        )

    def test_secrets_and_freeform_error_text_rejected(self):
        with self.assertRaises(ValueError):
            bridge_v3_health.write_snapshot(
                self.path, state="DEGRADED", poll_ok=False,
                last_error="token=secret", now=1000
            )

    def test_non_finite_or_negative_snapshot_timestamps_are_rejected(self):
        for epoch in (float("nan"), float("inf"), -1):
            with self.subTest(epoch=epoch):
                self.path.write_text(json.dumps({
                    "schema": 1, "state": "HEALTHY",
                    "updated_at": "invalid", "updated_epoch": epoch,
                    "poll_ok": True, "last_error": None,
                    "last_comment_id": 1,
                }))
                with self.assertRaises(ValueError):
                    bridge_v3_health.read_snapshot(self.path)

    def test_non_finite_and_invalid_write_timestamps_are_rejected(self):
        for instant in (float("nan"), float("inf"), -1, True, 1e308, 10 ** 1000):
            with self.subTest(instant=instant):
                with self.assertRaises(ValueError):
                    bridge_v3_health.write_snapshot(
                        self.path, state="HEALTHY", poll_ok=True, now=instant
                    )

    def test_poll_ok_requires_a_real_boolean(self):
        with self.assertRaises(ValueError):
            bridge_v3_health.write_snapshot(
                self.path, state="HEALTHY", poll_ok=1, now=1000
            )

    def test_symlink_rejected(self):
        real = Path(self.tmp.name) / "real"
        real.write_text("{}")
        self.path.symlink_to(real)
        with self.assertRaises(OSError):
            bridge_v3_health.read_snapshot(self.path)

    def test_duplicate_keys_and_nonfinite_json_values_are_rejected(self):
        for raw in ('{"schema":1,"schema":1}', '{"schema":1,"updated_epoch":NaN}'):
            with self.subTest(raw=raw):
                self.path.write_text(raw, encoding="utf-8")
                with self.assertRaises(ValueError):
                    bridge_v3_health.read_snapshot(self.path)

    def test_boolean_schema_is_rejected(self):
        self.path.write_text(json.dumps({
            "schema": True, "state": "HEALTHY",
            "updated_at": "1970-01-01T00:16:40+00:00",
            "updated_epoch": 1000, "poll_ok": True,
            "last_error": None, "last_comment_id": 1,
        }))
        with self.assertRaises(ValueError):
            bridge_v3_health.read_snapshot(self.path)

    def test_unhashable_state_values_are_rejected_as_value_errors(self):
        for state in ([], {}, ["HEALTHY"]):
            with self.subTest(state=state):
                self.path.write_text(json.dumps({
                    "schema": 1, "state": state,
                    "updated_at": "1970-01-01T00:16:40+00:00",
                    "updated_epoch": 1000, "poll_ok": True,
                    "last_error": None, "last_comment_id": 1,
                }))
                with self.assertRaises(ValueError):
                    bridge_v3_health.read_snapshot(self.path)

    def test_unknown_or_missing_snapshot_fields_are_rejected(self):
        valid = {
            "schema": 1, "state": "HEALTHY",
            "updated_at": "1970-01-01T00:16:40+00:00",
            "updated_epoch": 1000, "poll_ok": True,
            "last_error": None, "last_comment_id": 1,
        }
        for mutation in ("unknown", "missing"):
            with self.subTest(mutation=mutation):
                candidate = dict(valid)
                if mutation == "unknown":
                    candidate["unexpected"] = "must-not-be-ignored"
                else:
                    candidate.pop("last_comment_id")
                self.path.write_text(json.dumps(candidate), encoding="utf-8")
                with self.assertRaises(ValueError):
                    bridge_v3_health.read_snapshot(self.path)


    def test_updated_at_must_match_epoch_and_use_canonical_utc_format(self):
        valid = {
            "schema": 1, "state": "HEALTHY",
            "updated_at": "1970-01-01T00:16:40+00:00",
            "updated_epoch": 1000, "poll_ok": True,
            "last_error": None, "last_comment_id": 1,
        }
        invalid_values = (
            "invalid",
            "1970-01-01T00:16:40Z",
            "1970-01-01T01:16:40+01:00",
            "1970-01-01T00:16:41+00:00",
        )
        for updated_at in invalid_values:
            with self.subTest(updated_at=updated_at):
                candidate = dict(valid, updated_at=updated_at)
                self.path.write_text(json.dumps(candidate), encoding="utf-8")
                with self.assertRaises(ValueError):
                    bridge_v3_health.read_snapshot(self.path)

    def test_oversized_integer_snapshot_epoch_is_rejected(self):
        self.path.write_text(json.dumps({
            "schema": 1, "state": "HEALTHY",
            "updated_at": "1970-01-01T00:16:40+00:00",
            "updated_epoch": 10 ** 1000, "poll_ok": True,
            "last_error": None, "last_comment_id": 1,
        }), encoding="utf-8")
        with self.assertRaises(ValueError):
            bridge_v3_health.read_snapshot(self.path)

    def test_invalid_schema_rejected(self):
        self.path.write_text(json.dumps({"schema": 99}))
        with self.assertRaises(ValueError):
            bridge_v3_health.read_snapshot(self.path)


if __name__ == "__main__":
    unittest.main()
