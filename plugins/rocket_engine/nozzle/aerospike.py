"""Annular aerospike, v1: full-length ideal plug by the method of characteristics (L0).

External expansion around the cowl lip to a uniform, axial exit flow; the plug wall is placed
by mass conservation on each fan characteristic (``moc.ideal_plug``; Elhirtsi & Zebbiche 2023,
NASA SP-8120 pp. 20-21). The exit area is the lip circle, A_e = pi R_lip^2 = area_ratio * A_t.
Lengths: x = 0 at the plug throat point; the plug ends on the axis (full length, untruncated).
Angelino's approximation is a planned cross-check once a readable source is available.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq

from madphy.core.provenance import Fidelity, ModelFunction, Source, SourceKind, model
from madphy.core.units import Q_, Quantity
from rocket_engine.gasdyn.isentropic import _area_ratio
from rocket_engine.nozzle.moc import IdealPlug, ideal_plug
from rocket_engine.references import ALDO_ARGROW_1994, ELHIRTSI_ZEBBICHE_2023, NACA_1135, SP_8120

__all__ = ["AEROSPIKE_MODELS", "TRUNCATION_MODELS"]

_CITES = (
    ELHIRTSI_ZEBBICHE_2023.model_copy(update={"locator": "sec. 2, eqs. (4)-(8), Figs. 2-3"}),
    SP_8120.model_copy(update={"locator": "sec. 2.1.2.2, pp. 20-21, Fig. 9"}),
    ALDO_ARGROW_1994.model_copy(update={"locator": "p. 332, eqs. (1a)-(1b)"}),
    NACA_1135.model_copy(update={"locator": "eqs. (43), (45), (80), (171)"}),
)
_ASSUMPTIONS = (
    "ideal full-length plug, external expansion only (no shroud), untruncated (L0)",
    "straight sonic line at the throat; steady, irrotational, isentropic perfect gas",
    "constant gamma = CEA throat gamma; CEA's equilibrium exit Mach differs slightly",
    "no boundary layer; axisymmetric (annular) geometry",
)
_INPUTS = {"throat_area": "[area]", "area_ratio": "[]", "throat_gamma": "[]"}


def _num(q: Quantity) -> float:
    return float(q.to("dimensionless").magnitude)


@lru_cache(maxsize=32)
def _plug(area_ratio: float, gamma: float) -> IdealPlug:
    mach = float(brentq(lambda m: _area_ratio(m, gamma) - area_ratio, 1.0 + 1e-9, 100.0))
    return ideal_plug(mach, gamma, axisymmetric=True)


def _lip(throat_area: Quantity, area_ratio: Quantity) -> Quantity:
    return (throat_area * _num(area_ratio) / math.pi) ** 0.5


def _plug_model(
    key: str, output: str, what: str, fn: Callable[[IdealPlug, Quantity], Quantity]
) -> ModelFunction[...]:
    def compute(throat_area: Quantity, area_ratio: Quantity, throat_gamma: Quantity) -> Quantity:
        plug = _plug(_num(area_ratio), _num(throat_gamma))
        return fn(plug, _lip(throat_area, area_ratio))

    compute.__name__ = compute.__qualname__ = f"aerospike_{key}"
    compute.__doc__ = f"Ideal full-length annular aerospike: {what}."
    source = Source(kind=SourceKind.EQUATION, name=f"aerospike_ideal_plug_{key}", citations=_CITES)
    return model(
        source=source, fidelity=Fidelity.L0, inputs=_INPUTS, output=output, assumptions=_ASSUMPTIONS
    )(compute)


AEROSPIKE_MODELS: dict[str, ModelFunction[...]] = {
    "nozzle_contour_x": _plug_model(
        "contour_x",
        "[length]",
        "axial plug-wall coordinates from the throat",
        lambda p, r: (p.x - p.x[0]) * r,
    ),
    "nozzle_contour_r": _plug_model(
        "contour_r", "[length]", "plug-wall radius, throat to tip", lambda p, r: p.y * r
    ),
    "nozzle_length": _plug_model(
        "length",
        "[length]",
        "plug length from the throat to the tip",
        lambda p, r: (p.x[-1] - p.x[0]) * r,
    ),
    "exit_radius": _plug_model("exit_radius", "[length]", "cowl-lip radius", lambda p, r: 1.0 * r),
    "cowl_lip_x": _plug_model(
        "lip_x",
        "[length]",
        "axial position of the cowl lip from the plug throat point (straight sonic line)",
        lambda p, r: -p.x[0] * r,
    ),
    "contour_exit_mach": _plug_model(
        "exit_mach", "[]", "uniform exit Mach number", lambda p, r: Q_(p.mach_exit, "")
    ),
    "throat_wall_angle": _plug_model(
        "throat_angle",
        "[]",
        "throat flow inclination toward the axis, = nu(Me) (SP-8120 p. 21)",
        lambda p, r: Q_(p.throat_angle, "radian"),
    ),
    "plug_tangency_error": _plug_model(
        "tangency_error",
        "[]",
        "largest wall-to-flow angle over interior wall segments (streamline check)",
        lambda p, r: Q_(p.tangency_error, "radian"),
    ),
}

_TRUNC_CITE = ELHIRTSI_ZEBBICHE_2023.model_copy(
    update={"locator": "Table 5 (truncation as a % of the plug length L)"}
)
_TRUNC_INPUTS = {
    "nozzle_contour_x": "[length]",
    "nozzle_contour_r": "[length]",
    "truncation_fraction": "[]",
}
_TRUNC_ASSUMPTIONS = (
    "plug cut normal to the axis at (1 - f) of its length from the throat; flat base",
    "base pressure and base thrust not estimated (needs CFD or experiment, principles §7.3)",
)


def _cut(x: Quantity, r: Quantity, f: Quantity) -> tuple[np.ndarray, np.ndarray]:
    xm, rm = x.m_as("m"), r.m_as("m")
    xc = xm[0] + (1.0 - _num(f)) * (xm[-1] - xm[0])
    keep = xm < xc
    return np.append(xm[keep], xc), np.append(rm[keep], np.interp(xc, xm, rm))


def _trunc_model(
    key: str, what: str, fn: Callable[[np.ndarray, np.ndarray], object]
) -> ModelFunction[...]:
    def compute(
        nozzle_contour_x: Quantity, nozzle_contour_r: Quantity, truncation_fraction: Quantity
    ) -> Quantity:
        x, r = _cut(nozzle_contour_x, nozzle_contour_r, truncation_fraction)
        return Q_(fn(x, r), "m")

    compute.__name__ = compute.__qualname__ = f"aerospike_{key}"
    compute.__doc__ = f"Truncated annular aerospike: {what}."
    source = Source(kind=SourceKind.EQUATION, name=f"aerospike_{key}", citations=(_TRUNC_CITE,))
    return model(
        source=source,
        fidelity=Fidelity.L0,
        inputs=_TRUNC_INPUTS,
        output="[length]",
        assumptions=_TRUNC_ASSUMPTIONS,
    )(compute)


TRUNCATION_MODELS: dict[str, ModelFunction[...]] = {
    "truncated_contour_x": _trunc_model(
        "truncated_x", "axial plug-wall coordinates", lambda x, r: x
    ),
    "truncated_contour_r": _trunc_model("truncated_r", "plug-wall radius", lambda x, r: r),
    "base_radius": _trunc_model("base_radius", "radius of the flat base", lambda x, r: r[-1]),
}
