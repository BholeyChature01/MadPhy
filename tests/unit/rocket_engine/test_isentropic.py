"""Known-answer and property tests for the isentropic and Prandtl-Meyer relations.

Known answers: NACA Report 1135 (1953), Table II (supersonic flow, gamma = 1.4), rows
M = 2.00 and M = 3.00, and CLAUDE.md §9.
"""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from madphy.core.errors import OutOfRangeError, UnitError
from madphy.core.units import Q_
from rocket_engine.gasdyn.isentropic import (
    area_ratio,
    density_ratio,
    mach_from_area_ratio,
    mach_from_prandtl_meyer,
    max_prandtl_meyer_angle,
    prandtl_meyer_angle,
    pressure_ratio,
    temperature_ratio,
)

G = Q_(1.4, "")


def _m(x: float) -> object:
    return Q_(x, "")


@pytest.mark.parametrize(
    ("mach", "p", "rho", "t", "a", "nu_deg"),
    [
        (2.0, 0.1278, 0.2300, 0.5556, 1.688, 26.380),  # NACA 1135 Table II
        (3.0, None, None, None, 4.235, 49.757),  # NACA 1135 Table II
    ],
)
def test_naca_1135_table_ii(
    mach: float, p: float | None, rho: float | None, t: float | None, a: float, nu_deg: float
) -> None:
    m = _m(mach)
    if p is not None:
        assert pressure_ratio(m, G).m == pytest.approx(p, abs=5e-5)
        assert density_ratio(m, G).m == pytest.approx(rho, abs=5e-5)
        assert temperature_ratio(m, G).m == pytest.approx(t, abs=5e-5)
    assert area_ratio(m, G).m == pytest.approx(a, abs=5e-4)
    assert prandtl_meyer_angle(m, G).m_as("degree") == pytest.approx(nu_deg, abs=5e-4)


@pytest.mark.parametrize(("mach", "a", "nu"), [(2.0, 1.6875, 26.38), (3.0, 4.2346, 49.76)])
def test_claude_md_section_9(mach: float, a: float, nu: float) -> None:
    assert area_ratio(_m(mach), G).m == pytest.approx(a, abs=5e-5)
    assert prandtl_meyer_angle(_m(mach), G).m_as("degree") == pytest.approx(nu, abs=5e-3)


def test_max_prandtl_meyer_angle_naca_eq_172() -> None:
    assert max_prandtl_meyer_angle(G).m_as("degree") == pytest.approx(130.45, abs=5e-3)


def test_sonic_point() -> None:
    assert area_ratio(_m(1.0), G).m == pytest.approx(1.0)
    assert prandtl_meyer_angle(_m(1.0), G).m_as("degree") == pytest.approx(0.0, abs=1e-12)


gammas = st.floats(min_value=1.05, max_value=5 / 3)


@given(mach=st.floats(min_value=1.0001, max_value=20.0), gamma=gammas)
def test_supersonic_area_round_trip(mach: float, gamma: float) -> None:
    a = area_ratio(_m(mach), Q_(gamma, ""))
    back = mach_from_area_ratio(a, Q_(gamma, ""), branch="supersonic")
    assert back.m == pytest.approx(mach, rel=1e-8)


@given(mach=st.floats(min_value=0.01, max_value=0.9999), gamma=gammas)
def test_subsonic_area_round_trip(mach: float, gamma: float) -> None:
    a = area_ratio(_m(mach), Q_(gamma, ""))
    back = mach_from_area_ratio(a, Q_(gamma, ""), branch="subsonic")
    assert back.m == pytest.approx(mach, rel=1e-8)


@given(mach=st.floats(min_value=1.0001, max_value=20.0), gamma=gammas)
def test_prandtl_meyer_round_trip(mach: float, gamma: float) -> None:
    nu = prandtl_meyer_angle(_m(mach), Q_(gamma, ""))
    assert mach_from_prandtl_meyer(nu, Q_(gamma, "")).m == pytest.approx(mach, rel=1e-7)


def test_bad_inputs_rejected() -> None:
    with pytest.raises(UnitError):
        area_ratio(Q_(2.0, "m"), G)
    with pytest.raises(OutOfRangeError):
        area_ratio(_m(2.0), Q_(1.0, ""))
    with pytest.raises(OutOfRangeError):
        mach_from_area_ratio(Q_(0.5, ""), G, branch="supersonic")
    with pytest.raises(OutOfRangeError):
        prandtl_meyer_angle(_m(0.5), G)
    with pytest.raises(ValueError, match="branch"):
        mach_from_area_ratio(Q_(2.0, ""), G, branch="sideways")
