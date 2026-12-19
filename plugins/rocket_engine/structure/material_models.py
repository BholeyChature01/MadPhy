"""Material allowables as cited models: yield strength and mean thermal expansion read from the
wall material's sourced table at each segment's temperature.
"""

from __future__ import annotations

import inspect
from functools import cache
from typing import Any

import numpy as np

from madphy.core.provenance import (
    Fidelity,
    ModelFunction,
    Source,
    SourceKind,
    model,
)
from madphy.core.units import Q_, Quantity
from madphy.materials import load_material

HOT_PROFILE, COLD_PROFILE = "hot_wall_temperature_profile", "coolant_wall_temperature_profile"


_TABLE = "sourced material table, linear interpolation between points; no extrapolation"


_KINDS = {
    "liner_yield_strength": (
        "yield_strength",
        (HOT_PROFILE, COLD_PROFILE),
        "[pressure]",
        "liner yield at the liner mean temperature (T_wg + T_wc) / 2; SP-125 Sample Calc 4-4 "
        "takes F_ty at the cooler coolant-side wall temperature",
    ),
    "closeout_yield_strength": (
        "yield_strength",
        (COLD_PROFILE,),
        "[pressure]",
        "closeout yield at the coolant-side wall temperature (hotter than the closeout)",
    ),
    "thermal_expansion": (
        "thermal_strain",
        (HOT_PROFILE, COLD_PROFILE),
        "1 / [temperature]",
        "mean coefficient over the liner (eps(T_wg) - eps(T_wc)) / (T_wg - T_wc); the table "
        "segment slope where the drop is under 1 K",
    ),
}


def _compute(kind: str, table: Any, t: dict[str, Quantity]) -> Quantity:
    if kind == "closeout_yield_strength":
        return table.at(t[COLD_PROFILE])  # type: ignore[no-any-return]
    th, tc = t[HOT_PROFILE].m_as("K"), t[COLD_PROFILE].m_as("K")
    if kind == "liner_yield_strength":
        return table.at(Q_(0.5 * (th + tc), "K"))  # type: ignore[no-any-return]
    eh = table.at(Q_(th, "K")).m_as("")
    ec = table.at(Q_(tc, "K")).m_as("")
    dt = th - tc
    small = np.abs(dt) < 1.0
    tk, ev = np.asarray(table.temperature_k), np.asarray(table.values) * Q_(1, table.unit).m_as("")
    seg = np.clip(np.searchsorted(tk, 0.5 * (th + tc), side="right") - 1, 0, len(tk) - 2)
    slope = (ev[seg + 1] - ev[seg]) / (tk[seg + 1] - tk[seg])
    return Q_(np.where(small, slope, (eh - ec) / np.where(small, 1.0, dt)), "1/K")


@cache
def material_model(material: str, kind: str) -> ModelFunction[...]:
    """A cited model reading ``kind`` from the material's table (raises MaterialError)."""
    prop, inputs, output, assumption = _KINDS[kind]
    table = load_material(material).table(prop)

    def fn(**t: Quantity) -> Quantity:
        return _compute(kind, table, t)

    fn.__qualname__ = fn.__name__ = f"{material}_{kind}"
    fn.__doc__ = f"{kind} from the {material} table ({table.citation.short()})."
    fn.__signature__ = inspect.Signature(  # type: ignore[attr-defined]
        [inspect.Parameter(n, inspect.Parameter.KEYWORD_ONLY) for n in inputs]
    )
    return model(
        source=Source(
            kind=SourceKind.EQUATION, name=f"{material}_{prop}_table", citations=(table.citation,)
        ),
        fidelity=Fidelity.L0,
        inputs={n: "[temperature]" for n in inputs},
        output=output,
        assumptions=(_TABLE, f"{material} {prop}: {table.condition}", assumption),
    )(fn)
