"""Isentropic real-fluid orifice flow: liquid limit, choking, loud failures."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

from rocket_engine.cooling.coolant import CoolantError
from rocket_engine.injector.orifice import orifice_mass_flux

CP: Any = importlib.import_module("CoolProp.CoolProp")


def _h(fluid: str, t: float, p: float) -> float:
    return float(CP.PropsSI("H", "T", t, "P", p, fluid))


def test_liquid_limit_is_sp125_incompressible_orifice() -> None:
    # LOX at 90 K, 30 -> 25 bar: nearly incompressible, so G -> Cd sqrt(2 rho dp) (SP-125 4-40).
    p_up, p_dn, cd = 30e5, 25e5, 0.75
    rho = float(CP.PropsSI("D", "T", 90.0, "P", p_up, "Oxygen"))
    f = orifice_mass_flux("Oxygen", p_up, _h("Oxygen", 90.0, p_up), p_dn, cd)
    assert not f.choked
    assert f.mass_flux == pytest.approx(cd * (2 * rho * (p_up - p_dn)) ** 0.5, rel=2e-3)
    # SP-125 (4-40) solved for V: V = Cd sqrt(2 dp / rho).
    assert f.velocity == pytest.approx(cd * (2 * (p_up - p_dn) / rho) ** 0.5, rel=2e-3)


def test_mass_flux_rises_with_pressure_drop() -> None:
    h = _h("Methane", 600.0, 30e5)
    fluxes = [orifice_mass_flux("Methane", 30e5, h, p, 0.8).mass_flux for p in (28e5, 26e5, 24e5)]
    assert fluxes[0] < fluxes[1] < fluxes[2]


def test_gas_chokes_at_the_ideal_gas_critical_flux() -> None:
    # Nitrogen at 300 K, 10 bar is near-ideal: G* = p0 sqrt(g/(R T0)) (2/(g+1))^((g+1)/(2(g-1))).
    p0, t0, gam, r = 10e5, 300.0, 1.4, 8.314462618 / 0.0280134
    ideal = p0 * (gam / (r * t0)) ** 0.5 * (2 / (gam + 1)) ** ((gam + 1) / (2 * (gam - 1)))
    h = _h("Nitrogen", t0, p0)
    g_lo, _, choked_lo = orifice_mass_flux("Nitrogen", p0, h, 1e5, 1.0)
    g_mid, _, choked_mid = orifice_mass_flux("Nitrogen", p0, h, 4e5, 1.0)
    assert choked_lo and choked_mid
    assert g_lo == pytest.approx(g_mid, rel=1e-6)  # below critical, downstream no longer matters
    assert g_lo == pytest.approx(ideal, rel=1e-2)


def test_flashing_liquid_fails_loudly() -> None:
    # Saturated LOX at 5 bar expanding to 1 bar would flash: two-phase flow is not modelled.
    t_sat = float(CP.PropsSI("T", "P", 5e5, "Q", 0.0, "Oxygen"))
    h = float(CP.PropsSI("H", "P", 5e5, "Q", 0.0, "Oxygen"))
    assert t_sat > 90
    with pytest.raises(CoolantError, match="two-phase"):
        orifice_mass_flux("Oxygen", 5e5, h, 1e5, 0.8)


@pytest.mark.parametrize(("p_dn", "cd"), [(30e5, 0.8), (31e5, 0.8), (25e5, 0.0), (25e5, 1.2)])
def test_bad_arguments_raise(p_dn: float, cd: float) -> None:
    with pytest.raises(ValueError):
        orifice_mass_flux("Oxygen", 30e5, _h("Oxygen", 90.0, 30e5), p_dn, cd)
