"""Shared reading contract for the rate-of-rise rule.

The operational decision does not use a weighted score or a trained model.
This module only describes the sensor fields the rule reads.
"""

from typing import Protocol


class SensorReadingLike(Protocol):
    """The subset of SensorReading used by the rate-of-rise rule."""

    pk: int
    water_level_cm: float | None
    recorded_at: object
