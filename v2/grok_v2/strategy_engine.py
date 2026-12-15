"""Evidence-grounded goal strategy planning; never performs game actions."""

from typing import Any

from .game_state import GameObservation


class StrategyEngine:
    """Translate a high-level game goal into a cautious, evidence-based plan."""

    MAX_OBJECTIVE_LENGTH = 300
    MIN_CONFIDENCE = 0.5
    METRIC_ALIASES = ("mining_power", "mining_power_ehs", "my_power_ehs")

    def create_strategy(self, observation: GameObservation, objective: str) -> dict[str, Any]:
        if not isinstance(observation, GameObservation):
            raise ValueError("observation must be a GameObservation")
        if not isinstance(objective, str):
            raise ValueError("objective must be text")
        goal = objective.strip()
        if not goal or len(goal) > self.MAX_OBJECTIVE_LENGTH:
            raise ValueError("objective must contain 1–300 characters")

        lowered = goal.casefold()
        is_mining_goal = "mining power" in lowered or "daya mining" in lowered
        metric = next(
            (name for name in self.METRIC_ALIASES if name in observation.metrics),
            None,
        ) if is_mining_goal else None
        target_metric = metric or ("mining_power" if is_mining_goal else None)
        direction = "maximize" if is_mining_goal else None
        present = metric is not None
        confidence_ok = observation.confidence >= self.MIN_CONFIDENCE

        if not is_mining_goal:
            status = "objective_needs_metric_mapping"
            steps = [
                "Tentukan metrik game yang secara langsung mewakili tujuan.",
                "Kumpulkan observasi yang memuat metrik tersebut.",
                "Evaluasi perubahan hanya setelah tersedia observasi pembanding.",
            ]
        elif not present:
            status = "insufficient_evidence"
            steps = [
                "Kumpulkan observasi terverifikasi untuk metrik Mining Power.",
                "Jangan menganggap metrik yang tidak tercatat bernilai nol.",
                "Bandingkan observasi berikutnya sebelum menilai kemajuan.",
            ]
        elif not confidence_ok:
            status = "low_confidence"
            steps = [
                "Ambil ulang observasi dengan bukti yang lebih jelas.",
                "Tunda penilaian strategi sampai tingkat keyakinan memadai.",
            ]
        else:
            status = "evidence_ready"
            steps = [
                f"Gunakan {metric}={observation.metrics[metric]!r} sebagai baseline.",
                "Kumpulkan observasi baru setelah perubahan yang sah dan diizinkan.",
                "Bandingkan delta metrik terhadap baseline sebelum memperbarui strategi.",
            ]

        return {
            "game": observation.game,
            "objective": goal,
            "target_metric": target_metric,
            "observed_metric": metric,
            "direction": direction,
            "status": status,
            "evidence": {
                "observed_at": observation.observed_at,
                "source": observation.source,
                "confidence": float(observation.confidence),
                "metric_present": bool(present),
            },
            "steps": steps,
            "allowed_actions": [],
            "execution_enabled": False,
            "missing_values_are_unknown": True,
        }
