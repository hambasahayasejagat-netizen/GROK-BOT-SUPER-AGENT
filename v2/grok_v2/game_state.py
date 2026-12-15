"""Validated, evidence-aware game observations for the autonomous agent.

This module models what was actually observed. It does not infer missing values
or perform game actions.
"""
from dataclasses import dataclass
from datetime import datetime
import math
import re
from typing import Any, Mapping


_METRIC_KEY = re.compile(r"^[a-zA-Z][a-zA-Z0-9_.-]{0,63}$")
_ALLOWED_VALUE_TYPES = (str, int, float, bool, type(None))


def _parse_timestamp(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("observed_at must be a timezone-aware ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("observed_at must be a valid ISO-8601 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("observed_at must include a timezone")
    return parsed


@dataclass(frozen=True)
class GameObservation:
    """A single observation with provenance and explicit confidence."""

    game: str
    observed_at: str
    source: str
    confidence: float
    metrics: Mapping[str, Any]
    frame_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.game, str) or not self.game.strip() or len(self.game) > 80:
            raise ValueError("game must be a non-empty string of at most 80 characters")
        if not isinstance(self.source, str) or not self.source.strip() or len(self.source) > 40:
            raise ValueError("source must be a non-empty string of at most 40 characters")
        _parse_timestamp(self.observed_at)
        if isinstance(self.confidence, bool) or not isinstance(self.confidence, (int, float)):
            raise ValueError("confidence must be a number between 0 and 1")
        if not math.isfinite(float(self.confidence)) or not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be a finite number between 0 and 1")
        if not isinstance(self.metrics, Mapping) or len(self.metrics) > 100:
            raise ValueError("metrics must be a mapping with at most 100 entries")
        for key, value in self.metrics.items():
            if not isinstance(key, str) or not _METRIC_KEY.fullmatch(key):
                raise ValueError("metric names must be short identifier-like strings")
            if not isinstance(value, _ALLOWED_VALUE_TYPES):
                raise ValueError(f"unsupported value type for metric: {key}")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"metric {key} must be finite")
        if self.frame_id is not None and (
            not isinstance(self.frame_id, str) or len(self.frame_id) > 128
        ):
            raise ValueError("frame_id must be a string of at most 128 characters")

    def to_dict(self) -> dict[str, Any]:
        return {
            "game": self.game,
            "observed_at": self.observed_at,
            "source": self.source,
            "confidence": float(self.confidence),
            "metrics": dict(self.metrics),
            "frame_id": self.frame_id,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "GameObservation":
        if not isinstance(payload, Mapping):
            raise ValueError("observation payload must be a mapping")
        required = {"game", "observed_at", "source", "confidence", "metrics"}
        missing = required.difference(payload)
        if missing:
            raise ValueError("missing observation fields: " + ", ".join(sorted(missing)))
        return cls(
            game=payload["game"],
            observed_at=payload["observed_at"],
            source=payload["source"],
            confidence=payload["confidence"],
            metrics=payload["metrics"],
            frame_id=payload.get("frame_id"),
        )


def compare_observations(
    previous: GameObservation, current: GameObservation
) -> dict[str, Any]:
    """Compare observations without filling gaps or treating missing values as zero."""
    if not isinstance(previous, GameObservation) or not isinstance(current, GameObservation):
        raise ValueError("both inputs must be GameObservation instances")
    if previous.game.casefold() != current.game.casefold():
        raise ValueError("cannot compare observations from different games")
    before = _parse_timestamp(previous.observed_at)
    after = _parse_timestamp(current.observed_at)
    if after < before:
        raise ValueError("current observation cannot predate previous observation")

    deltas: dict[str, float] = {}
    unchanged: list[str] = []
    added: list[str] = []
    removed: list[str] = []
    for key in sorted(set(previous.metrics) | set(current.metrics)):
        if key not in previous.metrics:
            added.append(key)
            continue
        if key not in current.metrics:
            removed.append(key)
            continue
        old, new = previous.metrics[key], current.metrics[key]
        if (
            isinstance(old, (int, float)) and not isinstance(old, bool)
            and isinstance(new, (int, float)) and not isinstance(new, bool)
        ):
            delta = float(new) - float(old)
            if delta:
                deltas[key] = delta
            else:
                unchanged.append(key)
        elif old == new:
            unchanged.append(key)

    return {
        "game": current.game,
        "previous_observed_at": previous.observed_at,
        "current_observed_at": current.observed_at,
        "deltas": deltas,
        "unchanged": unchanged,
        "added": added,
        "removed": removed,
        "confidence": min(float(previous.confidence), float(current.confidence)),
        "missing_values_are_unknown": True,
    }
