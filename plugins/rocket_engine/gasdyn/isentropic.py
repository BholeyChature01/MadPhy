"""Isentropic one-dimensional flow and Prandtl-Meyer expansion of a perfect gas (L0).

Source: NACA Report 1135 (Ames Research Staff, 1953), eqs. (43)-(45) for the stagnation ratios,
eq. (80) for the area ratio, eqs. (171)-(172) for the Prandtl-Meyer angle. Known-answer values
from its Table II are in ``tests/unit/rocket_engine/test_isentropic.py``.

Valid for a calorically perfect gas (constant gamma) in steady, adiabatic, inviscid flow.
"""

from __future__ import annotations

import math

from scipy.optimize import brentq

from madphy.core.errors import OutOfRangeError
from madphy.core.provenance import Citation, Fidelity, Source, SourceKind, ValidRange, model
from madphy.core.units import Q_, Quantity
from rocket_engine.references import NACA_1135

__all__ = [
    "area_ratio",
    "density_ratio",
    "mach_from_area_ratio",
    "mach_from_prandtl_meyer",
    "max_prandtl_meyer_angle",
    "prandtl_meyer_angle",
    "pressure_ratio",
    "temperature_ratio",
]

_PERFECT = ("calorically perfect gas (constant gamma)", "steady one-dimensional flow")
_ISEN = (*_PERFECT, "isentropic (adiabatic, inviscid)")
_GAMMA_RANGE = {"gamma": ValidRange(min=Q_(1.0, ""), max=Q_(5 / 3, ""), note="1 < gamma <= 5/3")}
_MACH_GAMMA = {"mach": "[]", "gamma": "[]"}


def _cite(locator: str) -> tuple[Citation, ...]:
    return (NACA_1135.model_copy(update={"locator": locator}),)


def _f(q: Quantity) -> float:
    return float(q.to("dimensionless").magnitude)


def _gamma(gamma: Quantity) -> float:
    g = _f(gamma)
    if g <= 1.0:
        raise OutOfRangeError(f"gamma must be > 1, got {g}")
    return g


def _src(name: str, locator: str) -> Source:
    return Source(kind=SourceKind.EQUATION, name=name, citations=_cite(locator))


@model(
    source=_src("isentropic_temperature_ratio", "eq. (43)"),
    fidelity=Fidelity.L0,
    inputs=_MACH_GAMMA,
    output="[]",
    assumptions=(*_PERFECT, "adiabatic"),
    valid_ranges=_GAMMA_RANGE,
)
def temperature_ratio(mach: Quantity, gamma: Quantity) -> Quantity:
    """Static-to-stagnation temperature ratio T/Tt."""
    g, m = _gamma(gamma), _f(mach)
    return Q_(1.0 / (1.0 + 0.5 * (g - 1.0) * m * m), "")


@model(
    source=_src("isentropic_pressure_ratio", "eq. (44)"),
    fidelity=Fidelity.L0,
    inputs=_MACH_GAMMA,
    output="[]",
    assumptions=_ISEN,
    valid_ranges=_GAMMA_RANGE,
)
def pressure_ratio(mach: Quantity, gamma: Quantity) -> Quantity:
    """Static-to-stagnation pressure ratio p/pt."""
    g, m = _gamma(gamma), _f(mach)
    return Q_((1.0 + 0.5 * (g - 1.0) * m * m) ** (-g / (g - 1.0)), "")


@model(
    source=_src("isentropic_density_ratio", "eq. (45)"),
    fidelity=Fidelity.L0,
    inputs=_MACH_GAMMA,
    output="[]",
    assumptions=_ISEN,
    valid_ranges=_GAMMA_RANGE,
)
def density_ratio(mach: Quantity, gamma: Quantity) -> Quantity:
    """Static-to-stagnation density ratio rho/rho_t."""
    g, m = _gamma(gamma), _f(mach)
    return Q_((1.0 + 0.5 * (g - 1.0) * m * m) ** (-1.0 / (g - 1.0)), "")


def _area_ratio(m: float, g: float) -> float:
    e = (g + 1.0) / (2.0 * (g - 1.0))
    return float(((2.0 / (g + 1.0)) * (1.0 + 0.5 * (g - 1.0) * m * m)) ** e / m)


@model(
    source=_src("isentropic_area_ratio", "eq. (80)"),
    fidelity=Fidelity.L0,
    inputs=_MACH_GAMMA,
    output="[]",
    assumptions=_ISEN,
    valid_ranges={**_GAMMA_RANGE, "mach": ValidRange(min=Q_(0.0, ""), note="M > 0")},
)
def area_ratio(mach: Quantity, gamma: Quantity) -> Quantity:
    """Stream-tube area ratio A/A* for Mach number M."""
    g, m = _gamma(gamma), _f(mach)
    if m <= 0.0:
        raise OutOfRangeError(f"Mach number must be > 0, got {m}")
    return Q_(_area_ratio(m, g), "")


@model(
    source=_src("isentropic_mach_from_area_ratio", "eq. (80), solved for M"),
    fidelity=Fidelity.L0,
    inputs={"area_ratio": "[]", "gamma": "[]"},
    options=("branch",),
    output="[]",
    assumptions=(*_ISEN, "root found with scipy.optimize.brentq to xtol 1e-14"),
    valid_ranges={**_GAMMA_RANGE, "area_ratio": ValidRange(min=Q_(1.0, ""), note="A/A* >= 1")},
)
def mach_from_area_ratio(area_ratio: Quantity, gamma: Quantity, branch: str) -> Quantity:
    """Mach number for A/A* on the ``"subsonic"`` or ``"supersonic"`` branch."""
    g, a = _gamma(gamma), _f(area_ratio)
    if branch not in ("subsonic", "supersonic"):
        raise ValueError(f"branch must be 'subsonic' or 'supersonic', got {branch!r}")
    if a < 1.0:
        raise OutOfRangeError(f"A/A* must be >= 1, got {a}")
    if a == 1.0:
        return Q_(1.0, "")
    if branch == "subsonic":
        lo, hi = 1e-12, 1.0
    else:
        lo, hi = 1.0, 2.0
        while _area_ratio(hi, g) < a:
            hi *= 2.0
    return Q_(brentq(lambda m: _area_ratio(m, g) - a, lo, hi, xtol=1e-14, rtol=1e-14), "")


def _nu(m: float, g: float) -> float:
    k = math.sqrt((g + 1.0) / (g - 1.0))
    s = math.sqrt(m * m - 1.0)
    return k * math.atan(s / k) - math.atan(s)


@model(
    source=_src("prandtl_meyer_angle", "eq. (171)"),
    fidelity=Fidelity.L0,
    inputs=_MACH_GAMMA,
    output="[]",
    assumptions=_ISEN,
    valid_ranges={**_GAMMA_RANGE, "mach": ValidRange(min=Q_(1.0, ""), note="M >= 1")},
)
def prandtl_meyer_angle(mach: Quantity, gamma: Quantity) -> Quantity:
    """Prandtl-Meyer angle nu(M), the turn from M = 1 to M, in radians."""
    g, m = _gamma(gamma), _f(mach)
    if m < 1.0:
        raise OutOfRangeError(f"Prandtl-Meyer angle needs M >= 1, got {m}")
    return Q_(_nu(m, g), "radian")


@model(
    source=_src("prandtl_meyer_max_angle", "eq. (172)"),
    fidelity=Fidelity.L0,
    inputs={"gamma": "[]"},
    output="[]",
    assumptions=_ISEN,
    valid_ranges=_GAMMA_RANGE,
)
def max_prandtl_meyer_angle(gamma: Quantity) -> Quantity:
    """Maximum turning angle (M -> infinity): (sqrt((g+1)/(g-1)) - 1) * 90 degrees."""
    g = _gamma(gamma)
    return Q_((math.sqrt((g + 1.0) / (g - 1.0)) - 1.0) * 0.5 * math.pi, "radian")


@model(
    source=_src("prandtl_meyer_inverse", "eq. (171), solved for M"),
    fidelity=Fidelity.L0,
    inputs={"angle": "[]", "gamma": "[]"},
    output="[]",
    assumptions=(*_ISEN, "root found with scipy.optimize.brentq to xtol 1e-14"),
    valid_ranges=_GAMMA_RANGE,
)
def mach_from_prandtl_meyer(angle: Quantity, gamma: Quantity) -> Quantity:
    """Mach number whose Prandtl-Meyer angle is ``angle``."""
    g, nu = _gamma(gamma), _f(angle)
    nu_max = (math.sqrt((g + 1.0) / (g - 1.0)) - 1.0) * 0.5 * math.pi
    if not 0.0 <= nu < nu_max:
        raise OutOfRangeError(f"Prandtl-Meyer angle must be in [0, {nu_max:.6f}) rad, got {nu}")
    if nu == 0.0:
        return Q_(1.0, "")
    hi = 2.0
    while _nu(hi, g) < nu:
        hi *= 2.0
    return Q_(brentq(lambda m: _nu(m, g) - nu, 1.0, hi, xtol=1e-14, rtol=1e-14), "")
