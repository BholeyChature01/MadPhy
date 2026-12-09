"""Bell nozzle, v1: ideal minimum-length contour by the method of characteristics (L0).

The divergent wall from a sharp-cornered throat to a uniform, parallel exit flow
(``moc.minimum_length_nozzle``, Aldo & Argrow 1994 p. 332). The design exit Mach number is the
one whose isentropic area ratio (NACA 1135 eq. (80)) equals the engine's area ratio at CEA's
throat gamma, so the contour's exit area is a mass-conservation check against the sizing.

Reference length: NASA SP-8120 p. 12 states bell length as a percent of a 15-degree half-angle
conical nozzle with the same area ratio; ``reference_cone_length`` is that cone, from the throat.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from functools import lru_cache

from scipy.optimize import brentq

from madphy.core.provenance import Fidelity, ModelFunction, Source, SourceKind, model
from madphy.core.units import Q_, Quantity
from rocket_engine.gasdyn.isentropic import _area_ratio
from rocket_engine.nozzle.moc import MinimumLengthNozzle, minimum_length_nozzle
from rocket_engine.references import ALDO_ARGROW_1994, NACA_1135, SAUER_1947, SP_8120

__all__ = [
    "BELL_MODELS",
    "REFERENCE_CONE_HALF_ANGLE_DEG",
    "ROUNDED_BELL_MODELS",
    "SAUER_COMPARED_MIN_RATIO",
    "bell_length_fraction",
    "reference_cone_length",
    "throat_radius",
]

REFERENCE_CONE_HALF_ANGLE_DEG = 15.0  # NASA SP-8120 p. 12 ("80% bell" convention)

_CITES = (
    ALDO_ARGROW_1994.model_copy(update={"locator": "p. 332, eqs. (1a)-(1b), Fig. 1"}),
    NACA_1135.model_copy(update={"locator": "eqs. (43), (80), (171)"}),
)
_ASSUMPTIONS = (
    "ideal minimum-length contour: sharp throat corner, straight sonic line (L0)",
    "steady, irrotational, isentropic flow of a calorically perfect gas",
    "constant gamma = CEA throat gamma; CEA's equilibrium exit Mach differs slightly",
    "no boundary layer; circular cross-section (A = pi r^2)",
)
_INPUTS = {"throat_area": "[area]", "area_ratio": "[]", "throat_gamma": "[]"}

# Smallest rho_S / y_S in TM 1147's comparison with Oswatitsch and Rothstein (p. 18 table).
SAUER_COMPARED_MIN_RATIO = 10.0 / 3.0
_ROUNDED_CITES = (
    *_CITES,
    SAUER_1947.model_copy(update={"locator": "eqs. (8), (13a/b), (17)-(20a/b); table p. 18"}),
)
_ROUNDED_ASSUMPTIONS = (
    "ideal contour from a rounded throat: circular arc of radius throat_curvature_ratio * r_t "
    "downstream of the throat, then the wall streamline (L0)",
    "transonic start line from Sauer's first-order small-perturbation solution; TM 1147 "
    "compared it only for rho_S/y_S >= 10/3, its error grows as the ratio falls",
    "the exit Mach number is chosen so the contour's exit area equals the sized one with the "
    "start line's mass flux (nozzle_start_line_mass_ratio); the engine sizing itself does not "
    "include that discharge coefficient",
    *_ASSUMPTIONS[1:],
)
_ROUNDED_INPUTS = {**_INPUTS, "throat_curvature_ratio": "[]"}


def _num(q: Quantity) -> float:
    return float(q.to("dimensionless").magnitude)


@lru_cache(maxsize=32)
def _contour(area_ratio: float, gamma: float) -> MinimumLengthNozzle:
    return minimum_length_nozzle(_mach_for(area_ratio, gamma), gamma, axisymmetric=True)


@lru_cache(maxsize=32)
def _rounded_contour(area_ratio: float, gamma: float, ratio: float) -> MinimumLengthNozzle:
    """Rounded-throat contour whose exit area equals ``area_ratio`` throat areas: the wall
    streamline carries the start line's share of the 1-D flow, so the exit Mach number solves
    mass_ratio * A/A*(M) = area_ratio (the ratio depends on gamma and the arc only)."""
    first = minimum_length_nozzle(
        _mach_for(area_ratio, gamma), gamma, axisymmetric=True, throat_curvature=ratio
    )
    mach = _mach_for(area_ratio / first.start_line_mass_ratio, gamma)
    return minimum_length_nozzle(mach, gamma, axisymmetric=True, throat_curvature=ratio)


def _mach_for(area_ratio: float, gamma: float) -> float:
    return float(brentq(lambda m: _area_ratio(m, gamma) - area_ratio, 1.0 + 1e-9, 100.0))


def _rt(throat_area: Quantity) -> Quantity:
    return (throat_area / math.pi) ** 0.5


def _bell_model(
    key: str, output: str, what: str, fn: Callable[[MinimumLengthNozzle, Quantity], Quantity]
) -> ModelFunction[...]:
    def compute(throat_area: Quantity, area_ratio: Quantity, throat_gamma: Quantity) -> Quantity:
        return fn(_contour(_num(area_ratio), _num(throat_gamma)), _rt(throat_area))

    compute.__name__ = compute.__qualname__ = f"bell_{key}"
    compute.__doc__ = f"Ideal minimum-length bell: {what}."
    source = Source(kind=SourceKind.EQUATION, name=f"bell_minimum_length_{key}", citations=_CITES)
    return model(
        source=source,
        fidelity=Fidelity.L0,
        inputs=_INPUTS,
        output=output,
        assumptions=_ASSUMPTIONS,
    )(compute)


def _rounded_model(
    key: str, output: str, what: str, fn: Callable[[MinimumLengthNozzle, Quantity], Quantity]
) -> ModelFunction[...]:
    def compute(
        throat_area: Quantity,
        area_ratio: Quantity,
        throat_gamma: Quantity,
        throat_curvature_ratio: Quantity,
    ) -> Quantity:
        nozzle = _rounded_contour(
            _num(area_ratio), _num(throat_gamma), _num(throat_curvature_ratio)
        )
        return fn(nozzle, _rt(throat_area))

    compute.__name__ = compute.__qualname__ = f"rounded_bell_{key}"
    compute.__doc__ = f"Ideal bell from a rounded throat: {what}."
    source = Source(
        kind=SourceKind.EQUATION, name=f"bell_rounded_throat_{key}", citations=_ROUNDED_CITES
    )
    return model(
        source=source,
        fidelity=Fidelity.L0,
        inputs=_ROUNDED_INPUTS,
        output=output,
        assumptions=_ROUNDED_ASSUMPTIONS,
    )(compute)


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="circular_throat_radius",
        citations=(ALDO_ARGROW_1994.model_copy(update={"locator": "p. 332, throat radius"}),),
    ),
    fidelity=Fidelity.L0,
    inputs={"throat_area": "[area]"},
    output="[length]",
    assumptions=("circular cross-section (A = pi r^2)",),
)
def throat_radius(throat_area: Quantity) -> Quantity:
    """Radius of a circular throat of the given area."""
    return _rt(throat_area).to("m")


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="reference_cone_length",
        citations=(SP_8120.model_copy(update={"locator": "sec. 2.1.2, p. 12"}),),
    ),
    fidelity=Fidelity.L0,
    inputs={"throat_area": "[area]", "area_ratio": "[]"},
    output="[length]",
    assumptions=("15-degree half-angle cone from a sharp throat to the same exit area",),
)
def reference_cone_length(throat_area: Quantity, area_ratio: Quantity) -> Quantity:
    """Length of the 15-degree conical nozzle with the same area ratio (SP-8120 p. 12)."""
    rt = _rt(throat_area)
    length: Quantity = (rt * _num(area_ratio) ** 0.5 - rt) / math.tan(
        math.radians(REFERENCE_CONE_HALF_ANGLE_DEG)
    )
    return length.to("m")


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="bell_length_fraction",
        citations=(SP_8120.model_copy(update={"locator": "sec. 2.1.2, p. 12"}),),
    ),
    fidelity=Fidelity.L0,
    inputs={"nozzle_length": "[length]", "reference_cone_length": "[length]"},
    output="[]",
)
def bell_length_fraction(nozzle_length: Quantity, reference_cone_length: Quantity) -> Quantity:
    """Bell length as a fraction of the 15-degree reference cone ("80 % bell" = 0.8)."""
    return (nozzle_length / reference_cone_length).to("dimensionless")


_OUTPUTS: tuple[tuple[str, str, str, Callable[[MinimumLengthNozzle, Quantity], Quantity]], ...] = (
    ("contour_x", "[length]", "axial wall coordinates from the throat", lambda n, rt: n.x * rt),
    ("contour_r", "[length]", "wall radius along the contour", lambda n, rt: n.y * rt),
    ("length", "[length]", "throat-to-exit length", lambda n, rt: n.x[-1] * rt),
    ("exit_radius", "[length]", "exit radius from the contour", lambda n, rt: n.y[-1] * rt),
    (
        "exit_mach",
        "[]",
        "uniform exit Mach number of the contour",
        lambda n, rt: Q_(n.mach_exit, ""),
    ),
    (
        "throat_wall_angle",
        "[]",
        "wall angle where the kernel ends (corner, or arc attachment)",
        lambda n, rt: Q_(n.theta_star, "radian"),
    ),
)
_KEYS = {
    "contour_x": "nozzle_contour_x",
    "contour_r": "nozzle_contour_r",
    "length": "nozzle_length",
    "exit_radius": "exit_radius",
    "exit_mach": "contour_exit_mach",
    "throat_wall_angle": "throat_wall_angle",
}

ROUNDED_BELL_MODELS: dict[str, ModelFunction[...]] = {
    **{_KEYS[k]: _rounded_model(k, out, what, fn) for k, out, what, fn in _OUTPUTS},
    "nozzle_start_line_mass_ratio": _rounded_model(
        "start_line_mass_ratio",
        "[]",
        "Sauer start line mass flux over the 1-D sonic flux",
        lambda n, rt: Q_(n.start_line_mass_ratio, ""),
    ),
}

BELL_MODELS: dict[str, ModelFunction[...]] = {
    "nozzle_contour_x": _bell_model(
        "contour_x", "[length]", "axial wall coordinates from the throat", lambda n, rt: n.x * rt
    ),
    "nozzle_contour_r": _bell_model(
        "contour_r", "[length]", "wall radius along the contour", lambda n, rt: n.y * rt
    ),
    "nozzle_length": _bell_model(
        "length", "[length]", "throat-to-exit length", lambda n, rt: n.x[-1] * rt
    ),
    "exit_radius": _bell_model(
        "exit_radius", "[length]", "exit radius from the contour", lambda n, rt: n.y[-1] * rt
    ),
    "contour_exit_mach": _bell_model(
        "exit_mach",
        "[]",
        "uniform exit Mach number of the contour",
        lambda n, rt: Q_(n.mach_exit, ""),
    ),
    "throat_wall_angle": _bell_model(
        "throat_wall_angle",
        "[]",
        "initial wall angle theta* at the throat corner",
        lambda n, rt: Q_(n.theta_star, "radian"),
    ),
}
