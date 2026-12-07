"""Isentropic real-fluid orifice mass flux (SI floats).

Stagnation manifold state (p_up, h_up) expands isentropically to p_e:
    v_e = sqrt(2 (h_up - h(p_e, s_up)))      steady-flow energy equation, h0 = h + v^2/2
    G   = Cd * rho(p_e, s_up) * v_e          mass flux over the geometric hole area
    V   = G / rho_e = Cd * v_e               mean velocity over the hole (SP-125 eq. 4-39)
p_e is the downstream (chamber) pressure unless rho*v peaks at a higher pressure; then the flow
is choked and G is that peak. For a liquid rho is nearly constant and G -> Cd sqrt(2 rho dp),
NASA SP-125 eqs. (4-39)/(4-40). Properties from CoolProp (Bell et al. 2014). Two-phase
(flashing) expansion is not modelled and raises.
"""

from __future__ import annotations

from functools import lru_cache
from typing import NamedTuple

import numpy as np
from scipy.optimize import minimize_scalar

from rocket_engine.cooling.coolant import CP, CoolantError

__all__ = ["OrificeFlow", "orifice_mass_flux"]


class OrificeFlow(NamedTuple):
    mass_flux: float  # kg/(m^2 s) over the geometric hole area
    velocity: float  # m/s, mean over the hole area, Cd * v_e
    choked: bool


def _props(fluid: str, out: str, p: float, s: float) -> float:
    try:
        return float(CP.PropsSI(out, "P", p, "S", s, fluid))
    except ValueError as exc:
        raise CoolantError(f"CoolProp {fluid}: {out} at P={p:g}, S={s:g} failed: {exc}") from exc


@lru_cache(maxsize=256)
def orifice_mass_flux(
    fluid: str, p_up: float, h_up: float, p_down: float, cd: float
) -> OrificeFlow:
    """Mass flux and mean velocity through an orifice, and whether it is choked."""
    if not 0.0 < cd <= 1.0:
        raise ValueError(f"discharge coefficient must be in (0, 1], got {cd}")
    if not 0.0 < p_down < p_up:
        raise ValueError(f"need 0 < downstream {p_down:g} Pa < upstream {p_up:g} Pa")
    try:
        s = float(CP.PropsSI("S", "P", p_up, "H", h_up, fluid))
    except ValueError as exc:
        raise CoolantError(f"CoolProp {fluid}: manifold state failed: {exc}") from exc

    def jet_speed(p: float) -> float:
        return float(np.sqrt(2.0 * max(h_up - _props(fluid, "H", p, s), 0.0)))

    def flux(p: float) -> float:
        return _props(fluid, "D", p, s) * jet_speed(p)

    if 0.0 <= _props(fluid, "Q", p_down, s) <= 1.0:
        raise CoolantError(
            f"{fluid} flashes to two-phase expanding from {p_up / 1e5:.3g} to "
            f"{p_down / 1e5:.3g} bar; two-phase orifice flow is not modelled"
        )
    peak = minimize_scalar(lambda p: -flux(p), bounds=(p_down, p_up), method="bounded")
    g_down, g_peak = flux(p_down), -float(peak.fun)
    choked = g_peak > g_down * (1.0 + 1e-6)
    p_e = float(peak.x) if choked else p_down
    return OrificeFlow(cd * flux(p_e), cd * jet_speed(p_e), choked)
