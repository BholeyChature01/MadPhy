"""Ideal contour from a rounded throat (circular arc + Sauer start line, NACA TM 1147)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from rocket_engine.gasdyn.isentropic import _area_ratio
from rocket_engine.nozzle.moc import minimum_length_nozzle

G = 1.2


def _exit_area(n: object, axisymmetric: bool) -> float:
    y_e = float(n.y[-1])  # type: ignore[attr-defined]
    return y_e**2 if axisymmetric else y_e


@pytest.mark.parametrize(
    ("axisymmetric", "mach", "r"), [(True, 3.0, 1.5), (False, 2.0, 1.5), (True, 1.5, 6.0)]
)
def test_exit_area_matches_isentropic_area_ratio(axisymmetric: bool, mach: float, r: float) -> None:
    n = minimum_length_nozzle(mach, G, axisymmetric=axisymmetric, throat_curvature=r)
    # the streamline carries the start line's mass flux, so compare with that share of A/A*
    expected = _area_ratio(mach, G) * n.start_line_mass_ratio
    assert _exit_area(n, axisymmetric) == pytest.approx(expected, rel=5e-3)
    assert n.mach_exit == pytest.approx(mach, rel=1e-9)


def test_start_line_mass_ratio_is_close_to_one() -> None:
    n = minimum_length_nozzle(3.0, G, axisymmetric=True, throat_curvature=1.5)
    assert 0.97 < n.start_line_mass_ratio < 1.01


def test_wall_starts_level_at_the_throat_and_turns_on_the_arc() -> None:
    r = 1.5
    n = minimum_length_nozzle(3.0, G, axisymmetric=True, throat_curvature=r)
    assert (n.x[0], n.y[0], n.theta_wall[0]) == (0.0, 1.0, 0.0)
    assert np.all(np.diff(n.x) > 0) and np.all(np.diff(n.y) >= 0)
    on_arc = n.x <= r * math.sin(n.theta_star) + 1e-12
    assert np.count_nonzero(on_arc) >= 10
    xa, ya = n.x[on_arc], n.y[on_arc]
    assert np.hypot(xa, ya - 1.0 - r) == pytest.approx(r, rel=1e-12)
    assert float(n.theta_wall[on_arc].max()) == pytest.approx(n.theta_star, abs=1e-12)
    # past the arc the wall is the streamline: its slope follows the flow angle
    slope = np.arctan2(np.diff(n.y), np.diff(n.x))[~on_arc[1:]]
    flow = (0.5 * (n.theta_wall[1:] + n.theta_wall[:-1]))[~on_arc[1:]]
    assert np.max(np.abs(slope - flow)) < math.radians(0.5)


def test_length_grows_with_curvature() -> None:
    corner = minimum_length_nozzle(3.0, G, axisymmetric=True).x[-1]
    lengths = [
        minimum_length_nozzle(3.0, G, axisymmetric=True, throat_curvature=r).x[-1]
        for r in (1.5, 3.0, 6.0)
    ]
    assert corner < lengths[0] < lengths[1] < lengths[2]


@pytest.mark.parametrize(
    ("r", "mach", "match"),
    [
        (0.2, 3.0, "too small for Sauer"),  # the start line lies past the arc
        (0.5, 3.0, "not usable"),  # Sauer's line is so far off the net fails
        (1.5, 1.8, "larger curvature ratio"),  # the arc alone over-expands the axis
    ],
)
def test_out_of_reach_fails_loudly(r: float, mach: float, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        minimum_length_nozzle(mach, G, axisymmetric=True, throat_curvature=r)


def test_corner_path_is_unchanged() -> None:
    n = minimum_length_nozzle(3.0, G, axisymmetric=True)
    assert n.start_line_mass_ratio == 1.0
    assert (n.x[0], n.y[0]) == (0.0, 1.0)
    assert n.theta_wall[0] == pytest.approx(n.theta_star)
    assert math.isfinite(n.x[-1])
