"""Method of characteristics: minimum-length nozzle (sharp throat, straight sonic line).

Known answers (code verification, exact theory for planar flow):
* the wall angle at the throat corner is nu(Me)/2;
* exit half-height / throat half-height = A/A*(Me) (mass conservation).
Axisymmetric: exit radius^2 / throat radius^2 = A/A*(Me), and the error shrinks with refinement.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from rocket_engine.nozzle.moc import minimum_length_nozzle

GAMMA = 1.4


def _area_ratio(m: float, g: float) -> float:
    return (1 / m) * ((2 / (g + 1)) * (1 + (g - 1) / 2 * m * m)) ** ((g + 1) / (2 * (g - 1)))


def _nu(m: float, g: float) -> float:
    k = math.sqrt((g + 1) / (g - 1))
    return k * math.atan(math.sqrt((m * m - 1) / (k * k))) - math.atan(math.sqrt(m * m - 1))


@pytest.mark.parametrize("mach", [1.5, 2.0, 2.4, 3.0])
def test_planar_known_answers(mach: float) -> None:
    n = minimum_length_nozzle(mach, GAMMA, axisymmetric=False, n_char=40)
    assert n.theta_star == pytest.approx(_nu(mach, GAMMA) / 2, rel=2e-3)
    assert n.y[-1] == pytest.approx(_area_ratio(mach, GAMMA), rel=3e-3)
    assert n.mach_exit == pytest.approx(mach, rel=1e-6)


@pytest.mark.parametrize("mach", [2.0, 3.0])
def test_axisymmetric_mass_conservation(mach: float) -> None:
    n = minimum_length_nozzle(mach, GAMMA, axisymmetric=True, n_char=40)
    assert n.y[-1] ** 2 == pytest.approx(_area_ratio(mach, GAMMA), rel=3e-3)
    assert n.theta_star < _nu(mach, GAMMA) / 2  # axisymmetric turns less than planar


def test_axisymmetric_converges_with_refinement() -> None:
    target = _area_ratio(2.5, 1.2)
    errs = [
        abs(minimum_length_nozzle(2.5, 1.2, axisymmetric=True, n_char=n).y[-1] ** 2 / target - 1)
        for n in (10, 20, 40)
    ]
    assert errs[0] > errs[1] > errs[2]
    assert errs[2] < 5e-3


def test_contour_is_a_valid_wall() -> None:
    n = minimum_length_nozzle(2.4, 1.2, axisymmetric=True, n_char=30)
    assert n.x[0] == 0.0 and n.y[0] == 1.0
    assert np.all(np.diff(n.x) > 0)
    assert np.all(np.diff(n.y) >= 0)
    assert abs(n.theta_wall[-1]) < 0.02  # the wall streamline arrives parallel to the axis


def test_rejects_subsonic_exit() -> None:
    with pytest.raises(ValueError):
        minimum_length_nozzle(0.9, GAMMA, axisymmetric=True)
