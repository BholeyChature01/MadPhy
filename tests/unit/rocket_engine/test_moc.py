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
from scipy.optimize import brentq

from rocket_engine.nozzle.moc import ideal_plug, minimum_length_nozzle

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


# --- ideal plug (annular aerospike) -------------------------------------------------------------


def test_planar_plug_matches_simple_wave_closed_form() -> None:
    """Planar plug: each fan line is a simple-wave Mach line with uniform state, so mass
    conservation puts the wall at distance h* M A/A*(M) from the lip (exact)."""
    n, me = 20, 3.0
    p = ideal_plug(me, GAMMA, axisymmetric=False, n_char=n)
    assert len(p.x) == n + 1
    eps, nu_e = _area_ratio(me, GAMMA), _nu(me, GAMMA)
    for j, i in enumerate(range(n, 0, -1)):  # B (sonic, i = n) ... line 1
        nu = nu_e * (n - i) / n
        m = brentq(lambda mm, nu=nu: _nu(mm, GAMMA) - nu, 1.0, 50.0) if nu > 0 else 1.0
        phi = (nu - nu_e) - math.asin(1.0 / m)
        length = m * _area_ratio(m, GAMMA) / eps
        assert p.x[j] == pytest.approx(length * math.cos(phi), abs=2e-3)
        assert p.y[j] == pytest.approx(1.0 + length * math.sin(phi), abs=2e-3)
    assert p.x[-1] == pytest.approx(math.sqrt(me * me - 1.0)) and p.y[-1] == 0.0


def test_plug_throat_angle_sp8120_known_answer() -> None:
    """SP-8120 p. 21: throat flow angle = nu(Me), 'about 70 deg' for area ratio 10."""
    for g in (1.15, 1.2, 1.25):
        me = brentq(lambda m, g=g: _area_ratio(m, g) - 10.0, 1.01, 20.0)
        angle = math.degrees(ideal_plug(me, g, axisymmetric=True, n_char=10).throat_angle)
        assert 65.0 < angle < 75.0


def test_annular_plug_is_a_streamline_and_converges() -> None:
    errs = [ideal_plug(3.0, 1.4, axisymmetric=True, n_char=n).tangency_error for n in (20, 80)]
    assert errs[1] < errs[0] < math.radians(0.25)
    p = ideal_plug(3.0, 1.4, axisymmetric=True, n_char=40)
    assert 0 < p.y[0] < 1.0 and p.y[-1] == 0.0
    assert np.all(np.diff(p.x) > 0) and np.all(np.diff(p.y) < 0)


def test_low_exit_mach_plug_fails_loudly() -> None:
    # Near M = 1 the C+ and C- are almost antiparallel: at M_e 1.5 the net goes subsonic. The
    # designer must say so, not raise a bare math domain error.
    with pytest.raises(ValueError, match="ill-conditioned"):
        ideal_plug(1.5, 1.402, axisymmetric=True)


def test_m2_plug_wall_is_caught_by_the_tangency_check() -> None:
    # At M_e 2 the near-sonic wall points are wrong; the streamline check (ERROR at 0.5 deg in
    # verify/checks.py) is what flags it.
    assert math.degrees(ideal_plug(2.0, 1.402, axisymmetric=True).tangency_error) > 0.5
