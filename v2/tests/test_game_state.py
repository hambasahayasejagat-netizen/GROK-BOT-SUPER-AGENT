import unittest

from grok_v2.game_state import GameObservation, compare_observations


class GameObservationTests(unittest.TestCase):
    def make_observation(self, **overrides):
        values = {
            "game": "RollerCoin",
            "observed_at": "2026-12-16T10:00:00+07:00",
            "source": "screenshot_vision",
            "confidence": 0.9,
            "metrics": {"mining_power_ehs": 58.8, "battery": 74},
            "frame_id": "frame-1",
        }
        values.update(overrides)
        return GameObservation(**values)

    def test_round_trip_keeps_provenance_and_values(self):
        original = self.make_observation()
        restored = GameObservation.from_dict(original.to_dict())
        self.assertEqual(restored, original)

    def test_rejects_timezone_free_timestamp(self):
        with self.assertRaisesRegex(ValueError, "timezone"):
            self.make_observation(observed_at="2026-12-16T10:00:00")

    def test_rejects_invalid_confidence(self):
        with self.assertRaisesRegex(ValueError, "confidence"):
            self.make_observation(confidence=1.5)

    def test_rejects_non_finite_metric(self):
        with self.assertRaisesRegex(ValueError, "finite"):
            self.make_observation(metrics={"mining_power_ehs": float("nan")})

    def test_compare_reports_numeric_deltas_and_unknowns(self):
        previous = self.make_observation()
        current = self.make_observation(
            observed_at="2026-12-16T10:01:00+07:00",
            metrics={"mining_power_ehs": 60.1, "new_metric": 1},
        )
        result = compare_observations(previous, current)
        self.assertAlmostEqual(result["deltas"]["mining_power_ehs"], 1.3)
        self.assertEqual(result["added"], ["new_metric"])
        self.assertEqual(result["removed"], ["battery"])
        self.assertTrue(result["missing_values_are_unknown"])

    def test_does_not_compare_different_games(self):
        with self.assertRaisesRegex(ValueError, "different games"):
            compare_observations(
                self.make_observation(),
                self.make_observation(game="Other Game"),
            )

    def test_rejects_time_reversal(self):
        with self.assertRaisesRegex(ValueError, "predate"):
            compare_observations(
                self.make_observation(observed_at="2026-12-16T10:02:00+07:00"),
                self.make_observation(observed_at="2026-12-16T10:01:00+07:00"),
            )


if __name__ == "__main__":
    unittest.main()
