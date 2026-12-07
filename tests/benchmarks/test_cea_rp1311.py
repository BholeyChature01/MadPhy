"""Benchmark: the CEA wrapper against NASA RP-1311 Part II, Example 8 (published output).

Source: McBride & Gordon, NASA RP-1311 Part II (1996), pp. 145-146: H2(L) at 20.27 K and
O2(L) at 90.17 K, O/F = 5.55157, p_c = 53.3172 bar, equilibrium, infinite-area combustor.

Tolerances: the installed NASA ``cea`` uses the thermo database of NASA TP-2002-211556, newer
than the 1996 run, which moves temperatures by up to ~0.16 % and area ratios and pressures by
up to ~0.14 % (ADR-0004). Temperatures 0.25 %, area ratios and pressures 0.2 %, the rest 0.1 %.
"""

from __future__ import annotations

import pytest

from madphy.core.units import Q_, Quantity
from rocket_engine.thermochem import cea_rocket as c

pytestmark = pytest.mark.benchmark

PC = Q_(53.3172, "bar")
ARGS = {
    "fuel_temperature": Q_(20.27, "K"),
    "oxidizer_temperature": Q_(90.17, "K"),
    "mixture_ratio": Q_(5.55157, ""),
    "chamber_pressure": PC,
    "fuel": "H2(L)",
    "oxidizer": "O2(L)",
    "chemistry": "equilibrium",
}
T_TOL, AP_TOL, TOL = 2.5e-3, 2.0e-3, 1.0e-3


def _eps(x: float) -> dict[str, object]:
    return {**ARGS, "area_ratio": Q_(x, "")}


def _pe(pi_p: float) -> dict[str, object]:
    return {**ARGS, "exit_pressure": PC / pi_p}


def _m(q: Quantity, unit: str) -> float:
    return float(q.m_as(unit))


def test_chamber_and_throat() -> None:  # p. 145, CHAMBER column and c*
    a = _eps(25.0)
    assert _m(c.CHAMBER_TEMPERATURE.at_area_ratio(**a), "K") == pytest.approx(3389.27, rel=T_TOL)
    assert _m(c.CHAMBER_GAMMA.at_area_ratio(**a), "") == pytest.approx(1.1449, rel=TOL)
    assert _m(c.CHAMBER_MOLAR_MASS.at_area_ratio(**a), "g/mol") == pytest.approx(12.723, rel=TOL)
    assert _m(c.CHARACTERISTIC_VELOCITY.at_area_ratio(**a), "m/s") == pytest.approx(2333.4, rel=TOL)


@pytest.mark.parametrize(
    ("eps", "ivac", "mach", "pe_bar"),
    [
        (25.0, 4349.2, 3.850, 0.20462),
        (50.0, 4487.8, 4.382, 0.08135),
        (75.0, 4555.4, 4.714, 0.04742),
    ],
)
def test_assigned_area_ratios(eps: float, ivac: float, mach: float, pe_bar: float) -> None:
    a = _eps(eps)  # pp. 145-146, supersonic area ratio columns
    assert _m(c.VACUUM_SPECIFIC_IMPULSE.at_area_ratio(**a), "m/s") == pytest.approx(ivac, rel=TOL)
    assert _m(c.EXIT_MACH.at_area_ratio(**a), "") == pytest.approx(mach, rel=TOL)
    assert _m(c.EXIT_PRESSURE.at_area_ratio(**a), "bar") == pytest.approx(pe_bar, rel=AP_TOL)


@pytest.mark.parametrize(
    ("pi_p", "eps", "ivac", "mach"),
    [
        (10.0, 2.3489, 3516.6, 2.149),
        (100.0, 12.225, 4168.1, 3.333),
        (1000.0, 68.680, 4541.5, 4.640),
    ],
)
def test_assigned_pressure_ratios(pi_p: float, eps: float, ivac: float, mach: float) -> None:
    a = _pe(pi_p)  # p. 145, Pinf/P = 10, 100, 1000 columns
    assert _m(c.AREA_RATIO.at_exit_pressure(**a), "") == pytest.approx(eps, rel=AP_TOL)
    assert _m(c.VACUUM_SPECIFIC_IMPULSE.at_exit_pressure(**a), "m/s") == pytest.approx(
        ivac, rel=TOL
    )
    assert _m(c.EXIT_MACH.at_exit_pressure(**a), "") == pytest.approx(mach, rel=TOL)
