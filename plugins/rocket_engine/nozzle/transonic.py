"""Transonic throat flow: Sauer's small-perturbation solution and an MOC start line.

Sauer, NACA TM 1147 (1947), translated from DLF FB 1992 (1944). Velocities by the critical
speed a*, U = 1 + u, V = v (eqs. (3), (5)); lengths by the throat half-height or radius y_S;
origin at the point where the critical (sonic) curve cuts the axis. With the axis velocity
u0 = alpha x (eq. (11)) the potential equation (8), (k+1) u u_x - v_y - sigma v / y = 0, gives
(sigma = 0 flat, 1 round; eqs. (13a), (13b)):

    u = alpha x + (k+1) alpha^2 y^2 / (2 (1+sigma))
    v = (k+1) alpha^2 x y / (1+sigma) + (k+1)^2 alpha^3 y^3 / (2 (1+sigma) (3+sigma))

and, for a wall of radius of curvature rho_S at the throat (eqs. (19), (20a), (20b), (17a/b)):

    alpha = sqrt((1+sigma) / ((k+1) rho_S y_S)),  epsilon = (k+1) alpha y_S^2 / (2 (3+sigma))

where epsilon is the distance from the narrowest section (the streamline vertices, v = 0 at
the wall) downstream to the sonic axis point. The solution is first order in the
perturbations: TM 1147 p. 18 compares it with Oswatitsch and Rothstein's nozzle flows, and
its round-nozzle alpha is 0.50 against 0.42 at rho_S/y_S = 10/3, so its error grows as the
throat gets sharper.
"""

from __future__ import annotations

import math
from itertools import pairwise

from rocket_engine.nozzle.moc import Point, _flux

__all__ = ["sauer_constants", "sauer_start_line", "sauer_velocity", "start_line_mass_ratio"]

# Start line x = x0 (Sauer coordinates) with axis perturbation u0 = alpha x0 = _START_U: just
# supersonic on the axis so the MOC characteristics cross it cleanly. From the convergence
# study in docs/theory/nozzle_moc.md.
_START_U = 0.005


def sauer_constants(
    gamma: float, curvature_ratio: float, *, axisymmetric: bool
) -> tuple[float, float]:
    """alpha and epsilon (lengths by y_S) for throat wall curvature radius rho_S = ratio * y_S."""
    if not curvature_ratio > 0.0:
        raise ValueError(f"throat curvature ratio must be > 0, got {curvature_ratio}")
    s = 1.0 if axisymmetric else 0.0
    alpha = math.sqrt((1.0 + s) / ((gamma + 1.0) * curvature_ratio))
    return alpha, (gamma + 1.0) * alpha / (2.0 * (3.0 + s))


def sauer_velocity(
    x: float, y: float, gamma: float, alpha: float, *, axisymmetric: bool
) -> tuple[float, float]:
    """Perturbations (u, v) by a* at (x, y), eqs. (13a)/(13b); origin at the sonic axis point."""
    s = 1.0 if axisymmetric else 0.0
    k1 = gamma + 1.0
    u = alpha * x + k1 * alpha**2 * y**2 / (2.0 * (1.0 + s))
    v = k1 * alpha**2 * x * y / (1.0 + s) + k1**2 * alpha**3 * y**3 / (2.0 * (1.0 + s) * (3.0 + s))
    return u, v


def sauer_start_line(
    gamma: float, curvature_ratio: float, *, axisymmetric: bool, n_points: int
) -> list[Point]:
    """MOC start line from the axis to the wall, axis first.

    Throat coordinates: the narrowest section at x = 0, wall y = 1 on the arc of radius
    ``curvature_ratio`` centred at (0, 1 + ratio); velocities by the stagnation speed of sound
    a0 (a*/a0 = sqrt(2/(gamma+1)), NACA 1135 eq. (50)). The wall point keeps Sauer's speed and
    takes the arc's direction (the series satisfies the wall condition only approximately).
    """
    alpha, eps = sauer_constants(gamma, curvature_ratio, axisymmetric=axisymmetric)
    r = curvature_ratio
    x_sauer = _START_U / alpha
    x = x_sauer + eps
    if not x < r:
        raise ValueError(
            f"throat curvature ratio {r:g} is too small for Sauer's start line (the line at "
            f"x = {x:.3f} throat radii lies past the arc); use a ratio of about 0.5 or more"
        )
    y_wall = 1.0 + r - math.sqrt(r * r - x * x)
    c = math.sqrt(2.0 / (gamma + 1.0))
    line = []
    for j in range(n_points):
        y = y_wall * j / (n_points - 1)
        u, v = sauer_velocity(x_sauer, y, gamma, alpha, axisymmetric=axisymmetric)
        line.append(Point(x, y, (1.0 + u) * c, v * c))
    w = line[-1]
    speed, slope = math.hypot(w.vx, w.vy), math.asin(x / r)
    line[-1] = Point(x, y_wall, speed * math.cos(slope), speed * math.sin(slope))
    return line


def start_line_mass_ratio(line: list[Point], gamma: float, *, axisymmetric: bool) -> float:
    """Mass flux through ``line`` over the 1-D sonic flux through the throat (y = 1)."""
    g = gamma
    area = math.pi if axisymmetric else 1.0
    sonic = (2.0 / (g + 1.0)) ** (1.0 / (g - 1.0)) * math.sqrt(2.0 / (g + 1.0)) * area
    sigma = 1.0 if axisymmetric else 0.0
    return float(sum(_flux(p, q, g, sigma) for p, q in pairwise(line)) / sonic)
