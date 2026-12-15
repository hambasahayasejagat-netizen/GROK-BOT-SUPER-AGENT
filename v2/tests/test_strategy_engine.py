import unittest

from grok_v2.game_state import GameObservation
from grok_v2.strategy_engine import StrategyEngine


class TestStrategyEngine(unittest.TestCase):
    def setUp(self):
        self.engine = StrategyEngine()
        self.observation = GameObservation(
            game="RollerCoin",
            observed_at="2026-12-16T10:00:00+07:00",
            source="screenshot",
            confidence=0.9,
            metrics={"mining_power": 58.879},
        )

    def test_maps_mining_power_goal_to_observed_metric(self):
        result = self.engine.create_strategy(
            self.observation, "Optimalkan Mining Power saya"
        )
        self.assertEqual(result["target_metric"], "mining_power")
        self.assertEqual(result["observed_metric"], "mining_power")
        self.assertEqual(result["direction"], "maximize")
        self.assertEqual(result["status"], "evidence_ready")
        self.assertIn("mining_power=58.879", result["steps"][0])

    def test_accepts_realistic_ehs_metric_alias(self):
        observation = GameObservation(
            game="RollerCoin",
            observed_at="2026-12-16T10:00:00+07:00",
            source="screenshot",
            confidence=0.9,
            metrics={"mining_power_ehs": 58.879},
        )
        result = self.engine.create_strategy(observation, "Maximize Mining Power")
        self.assertEqual(result["target_metric"], "mining_power")
        self.assertEqual(result["observed_metric"], "mining_power_ehs")
        self.assertEqual(result["status"], "evidence_ready")

    def test_missing_metric_is_unknown_not_zero(self):
        observation = GameObservation(
            game="RollerCoin",
            observed_at="2026-12-16T10:00:00+07:00",
            source="screenshot",
            confidence=0.9,
            metrics={},
        )
        result = self.engine.create_strategy(observation, "Maximize Mining Power")
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertTrue(result["missing_values_are_unknown"])
        self.assertIsNone(result["observed_metric"])

    def test_unknown_objective_requires_metric_mapping(self):
        result = self.engine.create_strategy(self.observation, "Earn more rewards")
        self.assertEqual(result["status"], "objective_needs_metric_mapping")
        self.assertIsNone(result["target_metric"])

    def test_low_confidence_defers_strategy(self):
        observation = GameObservation(
            game="RollerCoin",
            observed_at="2026-12-16T10:00:00+07:00",
            source="screenshot",
            confidence=0.2,
            metrics={"mining_power": 58.879},
        )
        result = self.engine.create_strategy(observation, "Maximize Mining Power")
        self.assertEqual(result["status"], "low_confidence")

    def test_strategy_never_executes_actions(self):
        result = self.engine.create_strategy(self.observation, "Maximize Mining Power")
        self.assertEqual(result["allowed_actions"], [])
        self.assertFalse(result["execution_enabled"])

    def test_rejects_invalid_inputs(self):
        for objective in ("", " " * 2, None, "x" * 301):
            with self.subTest(objective=repr(objective)):
                with self.assertRaises(ValueError):
                    self.engine.create_strategy(self.observation, objective)


if __name__ == "__main__":
    unittest.main()
