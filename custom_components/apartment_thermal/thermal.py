"""Pure numerical model for an apartment with room and radiator states."""

from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class Design:
    """Discrete feedback design; time in the continuous model is hours."""

    a: np.ndarray
    b: np.ndarray
    d: np.ndarray
    ad: np.ndarray
    bd: np.ndarray
    dd: np.ndarray
    h: np.ndarray
    k: np.ndarray
    observer: np.ndarray
    g: np.ndarray
    laplacian: np.ndarray
    radiator_resistance: float
    sample_seconds: int

    def equilibrium(self, target: np.ndarray, outside: float):
        """Return full-state and heat-flow equilibrium for room targets."""
        demand = self.g @ (target - outside) + self.laplacian @ target
        state = np.r_[target, target + self.radiator_resistance * demand]
        return state, demand

    def control(self, estimated: np.ndarray, target: np.ndarray, outside: float):
        """Return unconstrained demand using equilibrium feedforward."""
        state, demand = self.equilibrium(target, outside)
        return demand - self.k @ (estimated - state)

    def advance(self, estimated, heating, outside, measured):
        """Advance one sample and correct using the next room measurement."""
        predicted = self.ad @ estimated + self.bd @ heating + self.dd * outside
        return predicted + self.observer @ (measured - self.h @ predicted)


def build_design(settings: dict) -> Design:
    """Build and validate the model, zero-order hold and feedback gains."""
    try:
        from scipy.linalg import expm
        from scipy.signal import place_poles
    except ImportError as err:
        raise RuntimeError("SciPy is required to build the thermal controller") from err
    rooms = settings["rooms"]
    n = len(rooms)
    if not n:
        raise ValueError("At least one room is required")
    resistance = np.array([r["resistance"] for r in rooms], dtype=float)
    capacitance = np.array([r["capacitance"] for r in rooms], dtype=float)
    rr = float(settings["radiator_resistance"])
    cr = float(settings["radiator_capacitance"])
    rw = float(settings["wall_resistance"])
    alpha = float(settings["door_factor"])
    damping = float(settings["damping"])
    frequency = float(settings["frequency"])
    sample = int(settings["sample_seconds"])
    vals = np.r_[resistance, capacitance, rr, cr, rw, alpha, damping, frequency]
    if not np.all(np.isfinite(vals)) or np.any(vals <= 0):
        raise ValueError("All resistances, capacitances and tuning values must be finite and positive")
    if alpha >= 1 or damping >= 1 or sample <= 0:
        raise ValueError("Door factor and damping must be below one; sample time must be positive")
    graph = settings["connections"]
    if len(graph) != n or any(len(row) != n for row in graph):
        raise ValueError("Connection matrix must be square and match the room count")
    conductance = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            edge = graph[i][j]
            if edge not in ("none", "wall", "door") or edge != graph[j][i] or (i == j and edge != "none"):
                raise ValueError("Connections must be symmetric with an empty diagonal")
            conductance[i, j] = {"none": 0, "wall": 1 / rw, "door": 1 / (alpha * rw)}[edge]
    laplacian = np.diag(conductance.sum(axis=1)) - conductance
    invc = np.diag(1 / capacitance)
    g = np.diag(1 / resistance)
    gr = np.eye(n) / rr
    a = np.block([[-invc @ (g + gr + laplacian), invc @ gr],
                  [gr / cr, -gr / cr]])
    b = np.vstack((np.zeros((n, n)), np.eye(n) / cr))
    d = np.r_[invc @ g @ np.ones(n), np.zeros(n)]
    h = np.hstack((np.eye(n), np.zeros((n, n))))
    dt = sample / 3600
    augmented = np.zeros((3*n+1, 3*n+1))
    augmented[:2*n, :2*n] = a
    augmented[:2*n, 2*n:3*n] = b
    augmented[:2*n, -1] = d
    transition = expm(augmented * dt)
    ad, bd, dd = transition[:2*n, :2*n], transition[:2*n, 2*n:3*n], transition[:2*n, -1]
    pole = complex(-damping * frequency, frequency * math.sqrt(1 - damping*damping))
    poles = [np.exp(pole * dt)] * n + [np.exp(pole.conjugate() * dt)] * n
    observer_poles = [np.exp(4 * pole * dt)] * n + [np.exp(4 * pole.conjugate() * dt)] * n
    try:
        k = place_poles(ad, bd, poles).gain_matrix
        # Observer corrects the prediction, so its error transition is (I-LH)Ad.
        l = place_poles(ad.T, (h @ ad).T, observer_poles).gain_matrix.T
    except (ValueError, np.linalg.LinAlgError) as err:
        raise ValueError(f"Cannot place controller or observer poles: {err}") from err
    if not np.isfinite(k).all() or not np.isfinite(l).all():
        raise ValueError("Controller or observer gain is not finite")
    return Design(a, b, d, ad, bd, dd, h, k, l, g, laplacian, rr, sample)
