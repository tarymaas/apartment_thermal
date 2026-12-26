"""Pure furnace/valve decision logic; this module does not operate hardware."""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Decision:
    """Desired actions and the next required time-based reevaluation."""

    furnace: str | None
    valves: tuple[float, ...] | None
    status: str
    reevaluate_after: float | None = None


def decide(
    *,
    enabled: bool,
    healthy: bool,
    observed_furnace: str | None,
    elapsed_seconds: float,
    desired_valves: list[float],
    observed_valves: list[float] | None,
    threshold: float,
    min_on: float,
    max_on: float,
    min_off: float,
    reduce_actuation: bool,
) -> Decision:
    """Evaluate one furnace/valve decision using observed hardware feedback.

    A caller must enforce requested deadlines and reevaluate after feedback or
    fault changes. ``healthy`` includes sensor, actuator and service health.
    """
    if not isinstance(enabled, bool) or not isinstance(healthy, bool):
        raise ValueError("Enabled and health flags must be boolean")
    if not enabled:
        return Decision(None, None, "disabled")
    numeric = [elapsed_seconds, threshold, min_on, max_on, min_off]
    if (not all(isinstance(v, (int, float)) and math.isfinite(v) for v in numeric)
            or elapsed_seconds < 0 or threshold < 0 or min_on < 0
            or max_on <= 0 or min_off < 0 or min_on > max_on):
        raise ValueError("Invalid furnace timing or threshold")
    if (not desired_valves or
            not all(isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v <= 100
                    for v in desired_valves)):
        healthy = False
    if (observed_valves is None or len(observed_valves) != len(desired_valves)
            or not all(isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v <= 100
                       for v in observed_valves)):
        healthy = False
    if observed_furnace not in ("on", "off"):
        healthy = False
    if not healthy:
        return Decision(None if observed_furnace == "off" else "off", None, "fault")

    desired = tuple(desired_valves)
    differs = any(abs(a - b) > 1e-6 for a, b in zip(desired, observed_valves, strict=True))
    demand = sum(desired) > threshold

    if observed_furnace == "on":
        if elapsed_seconds >= max_on:
            return Decision("off", None, "maximum_on_time")
        if not demand and elapsed_seconds >= min_on:
            return Decision("off", None, "no_demand")
        next_time = max_on - elapsed_seconds
        if not demand:
            next_time = min(next_time, min_on - elapsed_seconds)
            return Decision(None, None, "minimum_on_time", next_time)
        return Decision(None, desired if differs else None,
                        "heating", next_time)

    if not demand:
        return Decision(None, desired if differs and not reduce_actuation else None, "idle")
    if elapsed_seconds < min_off:
        return Decision(None, desired if differs and not reduce_actuation else None,
                        "minimum_off_time", min_off - elapsed_seconds)
    if differs:
        return Decision(None, desired, "preparing_valves")
    return Decision("on", None, "starting")
