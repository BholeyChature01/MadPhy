"""Sauer's transonic throat solution, NACA TM 1147 (1947): known answers and start line."""

from __future__ import annotations

import math

import numpy as np
import pytest

from rocket_engine.nozzle.transonic import sauer_constants, sauer_start_line, sauer_velocity

# TM 1147 p. 18 table, k = 1.4: (rho_S / y_S, alpha, epsilon) for flat and round nozzles.
FLAT = [(10.0, 0.20, 0.08), (5.0, 0.29, 0.12), (10.0 / 3.0, 0.35, 0.14)]
ROUND = [(10.0, 0.29, 0.09), (5.0, 0.41, 0.12)]


@pytest.mark.parametrize(("ratio", "alpha", "eps"), FLAT)
def test_flat_constants_match_tm1147_table(ratio: float, alpha: float, eps: float) -> None:
    a, e = sauer_constants(1.4, ratio, axisymmetric=False)
    assert a == pytest.approx(alpha, abs=0.005)
    assert e == pytest.approx(eps, abs=0.005)


@pytest.mark.parametrize(("ratio", "alpha", "eps"), ROUND)
def test_round_constants_match_tm1147_table(ratio: float, alpha: float, eps: float) -> None:
    a, e = sauer_constants(1.4, ratio, axisymmetric=True)
    assert a == pytest.approx(alpha, abs=0.005)
    assert e == pytest.approx(eps, abs=0.005)


def test_round_ten_thirds_follows_eq_20b() -> None:
    # the table prints epsilon 0.14 here; eq. (20b) gives (1/8) sqrt(2 * 2.4 * 0.3) = 0.150
    a, e = sauer_constants(1.4, 10.0 / 3.0, axisymmetric=True)
    assert a == pytest.approx(0.50, abs=0.005)
    assert e == pytest.approx(0.150, abs=0.0005)


@pytest.mark.parametrize("axisymmetric", [False, True])
def test_series_satisfies_eq_8(axisymmetric: bool) -> None:
    """(k+1) u du/dx - dv/dy - sigma v/y = 0 (TM 1147 eq. (8)) holds for eqs. (13a)/(13b)."""
    k, sigma, h = 1.25, 1.0 if axisymmetric else 0.0, 1e-5
    alpha, _ = sauer_constants(k, 2.0, axisymmetric=axisymmetric)
    rng = np.random.default_rng(3)

    def uv(x: float, y: float) -> tuple[float, float]:
        return sauer_velocity(x, y, k, alpha, axisymmetric=axisymmetric)

    for x, y in rng.uniform([-0.3, 0.1], [0.3, 1.0], size=(20, 2)):
        u, v = uv(x, y)
        ux = (uv(x + h, y)[0] - uv(x - h, y)[0]) / (2 * h)
        vy = (uv(x, y + h)[1] - uv(x, y - h)[1]) / (2 * h)
        assert (k + 1) * u * ux - vy - sigma * v / y == pytest.approx(0.0, abs=1e-8)


@pytest.mark.parametrize("axisymmetric", [False, True])
@pytest.mark.parametrize("ratio", [0.75, 1.5, 5.0])
def test_start_line(axisymmetric: bool, ratio: float) -> None:
    g = 1.2
    line = sauer_start_line(g, ratio, axisymmetric=axisymmetric, n_points=11)
    assert len(line) == 11
    axis, wall = line[0], line[-1]
    assert axis.y == 0.0 and axis.vy == 0.0
    assert all(p.x == pytest.approx(axis.x) for p in line)  # a straight line x = const
    assert axis.x > 0.0  # downstream of the geometric throat (x = 0)
    for p in line:  # supersonic everywhere: V^2 > a^2 = 1 - (g-1)/2 V^2 (velocities by a0)
        v2 = p.vx**2 + p.vy**2
        assert v2 > 1.0 - 0.5 * (g - 1.0) * v2
    # wall end on the arc centred at (0, 1 + R), flowing along the arc's tangent
    assert math.hypot(wall.x, wall.y - 1.0 - ratio) == pytest.approx(ratio, rel=1e-12)
    assert math.atan2(wall.vy, wall.vx) == pytest.approx(math.asin(wall.x / ratio), abs=1e-12)
