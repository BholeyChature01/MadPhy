"""Ideal rocket nozzle relations (L0): c*, thrust coefficient, throat area, mass flow.

Definitions follow NASA RP-1311 Part I (Gordon & McBride 1994), section 6.2, pp. 26-27:
I = F/mdot = u_e + (p_e - p_a) A_e / mdot (eq. 6.7), I_vac = I_sp + p_e A_e / mdot (eq. 6.9),
c* = p_c A_t / mdot (eq. 6.11, with p_inf = p_c for an infinite-area combustor) and
C_F = u_e / c* (eq. 6.13). Hence F = C_F p_c A_t with C_F = I / c*.

The closed-form ideal-gas c* and C_F additionally use NACA Report 1135 eqs. (43)-(45) at the
sonic throat and along an isentropic expansion with constant gamma.
"""

from __future__ import annotations

import math
from typing import Any

from madphy.core.constants import R_universal
from madphy.core.errors import OutOfRangeError
from madphy.core.provenance import Citation, Fidelity, Source, SourceKind, ValidRange, model
from madphy.core.units import Q_, Quantity
from rocket_engine.references import NACA_1135, RP_1311_P1

__all__ = [
    "characteristic_velocity_ideal",
    "exit_area",
    "fuel_mass_flow",
    "mass_flow",
    "oxidizer_mass_flow",
    "specific_impulse",
    "throat_area",
    "thrust_coefficient_at_ambient",
    "thrust_coefficient_ideal",
    "thrust_coefficient_max",
]


def _rp(locator: str) -> Citation:
    return RP_1311_P1.model_copy(update={"locator": locator})


_NACA_ISEN = NACA_1135.model_copy(update={"locator": "eqs. (43)-(45)"})
_IDEAL = (
    "calorically perfect gas (constant gamma)",
    "isentropic, one-dimensional, steady flow",
    "infinite-area combustor (stagnation conditions at the chamber)",
)
_GAMMA_RANGE = {"gamma": ValidRange(min=Q_(1.0, ""), max=Q_(5 / 3, ""), note="1 < gamma <= 5/3")}


def _f(q: Quantity) -> float:
    return float(q.to("dimensionless").magnitude)


def _gamma(gamma: Quantity) -> float:
    g = _f(gamma)
    if g <= 1.0:
        raise OutOfRangeError(f"gamma must be > 1, got {g}")
    return g


def _cf_momentum(g: float, pe_pc: float) -> float:
    """u_e / c* for an ideal gas expanding from p_c to p_e."""
    k = 2.0 * g * g / (g - 1.0) * (2.0 / (g + 1.0)) ** ((g + 1.0) / (g - 1.0))
    return math.sqrt(k * (1.0 - pe_pc ** ((g - 1.0) / g)))


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="characteristic_velocity_ideal",
        citations=(_rp("eq. (6.11)"), _NACA_ISEN),
    ),
    fidelity=Fidelity.L0,
    inputs={
        "gamma": "[]",
        "molar_mass": "[mass] / [substance]",
        "chamber_temperature": "[temperature]",
    },
    output="[velocity]",
    assumptions=_IDEAL,
    valid_ranges=_GAMMA_RANGE,
)
def characteristic_velocity_ideal(
    gamma: Quantity, molar_mass: Quantity, chamber_temperature: Quantity
) -> Quantity:
    """c* = sqrt(R T_c / gamma) * ((gamma + 1)/2)^((gamma + 1)/(2 (gamma - 1)))."""
    g = _gamma(gamma)
    rt = float((R_universal * chamber_temperature / molar_mass).to("m**2/s**2").magnitude)
    return Q_(math.sqrt(rt / g) * (0.5 * (g + 1.0)) ** ((g + 1.0) / (2.0 * (g - 1.0))), "m/s")


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="thrust_coefficient_ideal",
        citations=(_rp("eqs. (6.7), (6.11), (6.13)"), _NACA_ISEN),
    ),
    fidelity=Fidelity.L0,
    inputs={
        "gamma": "[]",
        "exit_pressure_ratio": "[]",
        "ambient_pressure_ratio": "[]",
        "area_ratio": "[]",
    },
    output="[]",
    assumptions=_IDEAL,
    valid_ranges=_GAMMA_RANGE,
)
def thrust_coefficient_ideal(
    gamma: Quantity,
    exit_pressure_ratio: Quantity,
    ambient_pressure_ratio: Quantity,
    area_ratio: Quantity,
) -> Quantity:
    """C_F = u_e/c* + (p_e/p_c - p_a/p_c) * A_e/A_t, all pressure ratios relative to p_c."""
    g, pe, pa, eps = (
        _gamma(gamma),
        _f(exit_pressure_ratio),
        _f(ambient_pressure_ratio),
        _f(area_ratio),
    )
    if not 0.0 <= pe < 1.0:
        raise OutOfRangeError(f"p_e/p_c must be in [0, 1), got {pe}")
    return Q_(_cf_momentum(g, pe) + (pe - pa) * eps, "")


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="thrust_coefficient_max",
        citations=(_rp("eqs. (6.7), (6.11), (6.13)"), _NACA_ISEN),
    ),
    fidelity=Fidelity.L0,
    inputs={"gamma": "[]"},
    output="[]",
    assumptions=(*_IDEAL, "infinite expansion into vacuum (p_e = p_a = 0)"),
    valid_ranges=_GAMMA_RANGE,
)
def thrust_coefficient_max(gamma: Quantity) -> Quantity:
    """Upper bound of C_F for a given gamma (infinite area ratio, vacuum)."""
    return Q_(_cf_momentum(_gamma(gamma), 0.0), "")


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="thrust_coefficient_at_ambient",
        citations=(_rp("eqs. (6.7), (6.9), (6.11)"),),
    ),
    fidelity=Fidelity.L0,
    inputs={
        "vacuum_specific_impulse": "[velocity]",
        "characteristic_velocity": "[velocity]",
        "area_ratio": "[]",
        "ambient_pressure": "[pressure]",
        "chamber_pressure": "[pressure]",
    },
    output="[]",
    assumptions=("infinite-area combustor (p_inf = p_c)", "one-dimensional exit flow"),
)
def thrust_coefficient_at_ambient(
    vacuum_specific_impulse: Quantity,
    characteristic_velocity: Quantity,
    area_ratio: Quantity,
    ambient_pressure: Quantity,
    chamber_pressure: Quantity,
) -> Quantity:
    """C_F(p_a) = I_vac/c* - (p_a/p_c) * A_e/A_t. ``ambient_pressure`` may be a list (a sweep)."""
    ivac_c = _f(vacuum_specific_impulse / characteristic_velocity)
    pa_pc: Any = (ambient_pressure / chamber_pressure).m_as("dimensionless")  # float or array
    return Q_(ivac_c - pa_pc * _f(area_ratio), "")


@model(
    source=Source(
        kind=SourceKind.EQUATION, name="throat_area", citations=(_rp("eqs. (6.7), (6.11), (6.13)"),)
    ),
    fidelity=Fidelity.L0,
    inputs={"thrust": "[force]", "thrust_coefficient": "[]", "chamber_pressure": "[pressure]"},
    output="[area]",
    assumptions=("F = C_F p_c A_t",),
)
def throat_area(
    thrust: Quantity, thrust_coefficient: Quantity, chamber_pressure: Quantity
) -> Quantity:
    """A_t = F / (C_F p_c)."""
    cf = _f(thrust_coefficient)
    if cf <= 0.0:
        raise OutOfRangeError(f"thrust coefficient must be > 0, got {cf}")
    return (thrust / (cf * chamber_pressure)).to("m**2")


@model(
    source=Source(kind=SourceKind.EQUATION, name="mass_flow", citations=(_rp("eq. (6.11)"),)),
    fidelity=Fidelity.L0,
    inputs={
        "chamber_pressure": "[pressure]",
        "throat_area": "[area]",
        "characteristic_velocity": "[velocity]",
    },
    output="[mass] / [time]",
    assumptions=("choked throat", "infinite-area combustor (p_inf = p_c)"),
)
def mass_flow(
    chamber_pressure: Quantity, throat_area: Quantity, characteristic_velocity: Quantity
) -> Quantity:
    """mdot = p_c A_t / c*."""
    return (chamber_pressure * throat_area / characteristic_velocity).to("kg/s")


@model(
    source=Source(
        kind=SourceKind.EQUATION, name="specific_impulse", citations=(_rp("eqs. (6.7), (6.11)"),)
    ),
    fidelity=Fidelity.L0,
    inputs={"thrust_coefficient": "[]", "characteristic_velocity": "[velocity]"},
    output="[velocity]",
    assumptions=("infinite-area combustor (p_inf = p_c)",),
)
def specific_impulse(thrust_coefficient: Quantity, characteristic_velocity: Quantity) -> Quantity:
    """I = F/mdot = C_F c* (N s/kg, i.e. m/s)."""
    return (thrust_coefficient * characteristic_velocity).to("m/s")


@model(
    source=Source(kind=SourceKind.EQUATION, name="exit_area", citations=(_rp("eq. (6.14)"),)),
    fidelity=Fidelity.L0,
    inputs={"throat_area": "[area]", "area_ratio": "[]"},
    output="[area]",
)
def exit_area(throat_area: Quantity, area_ratio: Quantity) -> Quantity:
    """A_e = (A_e/A_t) A_t."""
    return (throat_area * area_ratio).to("m**2")


_OF = (_rp("eq. (9.5): o/f is the oxidant-to-fuel mass ratio"),)


@model(
    source=Source(kind=SourceKind.EQUATION, name="fuel_mass_flow", citations=_OF),
    fidelity=Fidelity.L0,
    inputs={"mass_flow": "[mass] / [time]", "mixture_ratio": "[]"},
    output="[mass] / [time]",
)
def fuel_mass_flow(mass_flow: Quantity, mixture_ratio: Quantity) -> Quantity:
    """mdot_f = mdot / (1 + o/f)."""
    return (mass_flow / (1.0 + _f(mixture_ratio))).to("kg/s")


@model(
    source=Source(kind=SourceKind.EQUATION, name="oxidizer_mass_flow", citations=_OF),
    fidelity=Fidelity.L0,
    inputs={"mass_flow": "[mass] / [time]", "mixture_ratio": "[]"},
    output="[mass] / [time]",
)
def oxidizer_mass_flow(mass_flow: Quantity, mixture_ratio: Quantity) -> Quantity:
    """mdot_o = mdot (o/f) / (1 + o/f)."""
    r = _f(mixture_ratio)
    return (mass_flow * r / (1.0 + r)).to("kg/s")
