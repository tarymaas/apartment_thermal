"""Valve-position quantization without Home Assistant dependencies."""

import math


def rounded_percent(value: float, increment: int) -> float:
    """Round to the closest increment or endpoint; break ties upward."""
    if not math.isfinite(value):
        raise ValueError("Valve position must be finite")
    if isinstance(increment, bool) or not isinstance(increment, int) or not 0 <= increment <= 100:
        raise ValueError("Valve rounding increment must be an integer from 0 to 100")
    value = min(100.0, max(0.0, float(value)))
    if increment == 0:
        return value
    candidates = [0, 100, *range(0, 101, increment)]
    return float(min(candidates, key=lambda x: (abs(x - value), -x)))
