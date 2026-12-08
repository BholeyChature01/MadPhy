"""Liner and jacket stress (Phase 5, L0) at every cooling-march segment.

Liner, used by the design (milled channels): the ribs tie the liner to the closeout, so the
liner strip between two ribs is a beam with both ends fixed under the net pressure
dp = p_co - p_g (Roark, Table 8.1): M = dp w^2 / 12 at the ribs and sigma_b = 6 M / t^2
= dp w^2 / (2 t^2), w the channel width. The thermal term of SP-125 eq. (4-31) is added:
    S = dp w^2 / (2 t^2)  +  E alpha (T_wg - T_wc) / (2 (1 - nu)).
At the rib root the gas-side fibre is compressed by both terms, so their magnitudes add
(conservative). No hoop load is credited to the liner.

SP-125 eq. (4-31), p. 109, the coaxial inner shell (no ribs), is kept as ``liner_stress`` for
the Sample Calc 4-4 benchmark:
    S_c = (p_co - p_g) R / t  +  E alpha q t / (2 (1 - nu) k)
with q t / k = T_wg - T_wc (SP-125 eq. 4-19, the same 1D conduction the march solves).
Jacket (outer closeout): hoop equilibrium of a half ring cut through a channel, per unit length
(the free body behind the thin-cylinder sigma = q R / t, Roark Table 13.1): gas pressure on the
liner gives 2 p_g r, and the coolant on the two cut faces adds 2 p_co h, so the solid layers carry
p_g r + p_co h. All of it is given to the closeout:
    sigma_o = (p_g r + p_co h) / t_o,   t_o = wall_thickness - t_liner - h_channel.
The coolant pressure is internal to the wall; SP-125's coaxial outer shell (p_co R_o / t_o,
p. 109) assumes a liner free to move inward, which bonded ribs prevent.

Allowables: the yield strength comes from the wall material's sourced table at each
segment's own temperature: the liner at its mean temperature (T_wg + T_wc) / 2, the closeout at
the coolant-side wall temperature (hotter than the closeout itself, so conservative). SP-125
Sample Calc 4-4 (p. 111) takes F_ty at the coolant-side wall temperature (1000 R against
T_wg = 1188 R); the liner mean used here is hotter, so more conservative. The thermal term uses
the mean expansion coefficient over the liner, alpha = (eps(T_wg) - eps(T_wc)) / (T_wg - T_wc)
from the table's thermal strain eps(T), so E alpha (T_wg - T_wc) equals E (eps(T_wg) - eps(T_wc))
exactly. A spec may override yield (with the temperature it applies up to) and alpha.

Elastic only. Not modelled: liner-closeout thermal mismatch, low-cycle fatigue, creep,
buckling, rib stresses, stress concentration at the rib fillet. The modulus, Poisson's ratio
and safety factor are user-supplied spec inputs.
"""

from __future__ import annotations

import inspect
from functools import cache
from typing import Any

import numpy as np

from madphy.core.design import Design
from madphy.core.provenance import (
    Fidelity,
    ModelFunction,
    Source,
    SourceKind,
    Value,
    get_model_info,
    model,
)
from madphy.core.units import Q_, Quantity
from madphy.materials import MaterialError, load_material
from rocket_engine.references import ROARK_2002, SP_125
from rocket_engine.spec import BellNozzle, RocketEngineSpec

__all__ = [
    "MODELS",
    "design_structure",
    "jacket_hoop_stress",
    "liner_mid_radius",
    "liner_rib_span_stress",
    "liner_stress",
    "material_model",
]

_ELASTIC = "linear elastic; no fatigue, creep or buckling"


def _thermal(
    hot: Quantity, cold: Quantity, modulus: Quantity, expansion: Quantity, nu: Quantity
) -> Any:
    """SP-125 eq. (4-31) thermal term E alpha (T_wg - T_wc) / (2 (1 - nu)), in Pa."""
    dt = hot.m_as("K") - cold.m_as("K")
    return modulus.m_as("Pa") * expansion.m_as("1/K") * dt / (2.0 * (1.0 - nu.m_as("")))


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="coaxial_shell_liner_stress",
        citations=(SP_125.model_copy(update={"locator": "eq. (4-31) p. 109; eq. (4-19)"}),),
    ),
    fidelity=Fidelity.L0,
    inputs={
        "coolant_pressure_profile": "[pressure]",
        "gas_static_pressure_profile": "[pressure]",
        "liner_radius_profile": "[length]",
        "liner_thickness": "[length]",
        "hot_wall_temperature_profile": "[temperature]",
        "coolant_wall_temperature_profile": "[temperature]",
        "elastic_modulus": "[pressure]",
        "thermal_expansion": "1 / [temperature]",
        "poisson_ratio": "[]",
    },
    output="[pressure]",
    assumptions=(
        _ELASTIC,
        "liner treated as a coaxial inner shell (SP-125 Fig. 4-28): ribs give no hoop support",
    ),
)
def liner_stress(
    coolant_pressure_profile: Quantity,
    gas_static_pressure_profile: Quantity,
    liner_radius_profile: Quantity,
    liner_thickness: Quantity,
    hot_wall_temperature_profile: Quantity,
    coolant_wall_temperature_profile: Quantity,
    elastic_modulus: Quantity,
    thermal_expansion: Quantity,
    poisson_ratio: Quantity,
) -> Quantity:
    """S_c per segment (compressive, magnitude): SP-125 eq. (4-31)."""
    dp = coolant_pressure_profile.m_as("Pa") - gas_static_pressure_profile.m_as("Pa")
    pressure = dp * liner_radius_profile.m_as("m") / liner_thickness.m_as("m")
    thermal = _thermal(
        hot_wall_temperature_profile,
        coolant_wall_temperature_profile,
        elastic_modulus,
        thermal_expansion,
        poisson_ratio,
    )
    return Q_(pressure + thermal, "Pa").to("MPa")


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="rib_span_liner_stress",
        citations=(ROARK_2002, SP_125.model_copy(update={"locator": "eq. (4-31) thermal term"})),
    ),
    fidelity=Fidelity.L0,
    inputs={
        "coolant_pressure_profile": "[pressure]",
        "gas_static_pressure_profile": "[pressure]",
        "channel_width_profile": "[length]",
        "liner_thickness": "[length]",
        "hot_wall_temperature_profile": "[temperature]",
        "coolant_wall_temperature_profile": "[temperature]",
        "elastic_modulus": "[pressure]",
        "thermal_expansion": "1 / [temperature]",
        "poisson_ratio": "[]",
    },
    output="[pressure]",
    assumptions=(
        _ELASTIC,
        "liner strip between ribs is a beam with both ends fixed (rigid ribs), uniform net "
        "pressure; no hoop load credited to the liner",
        "rib-root bending and thermal stress both compress the gas-side fibre: magnitudes added",
    ),
)
def liner_rib_span_stress(
    coolant_pressure_profile: Quantity,
    gas_static_pressure_profile: Quantity,
    channel_width_profile: Quantity,
    liner_thickness: Quantity,
    hot_wall_temperature_profile: Quantity,
    coolant_wall_temperature_profile: Quantity,
    elastic_modulus: Quantity,
    thermal_expansion: Quantity,
    poisson_ratio: Quantity,
) -> Quantity:
    """dp w^2 / (2 t^2) + SP-125 thermal term, per segment (magnitude)."""
    dp = coolant_pressure_profile.m_as("Pa") - gas_static_pressure_profile.m_as("Pa")
    bend = (
        np.abs(dp) * channel_width_profile.m_as("m") ** 2 / (2.0 * liner_thickness.m_as("m") ** 2)
    )
    thermal = _thermal(
        hot_wall_temperature_profile,
        coolant_wall_temperature_profile,
        elastic_modulus,
        thermal_expansion,
        poisson_ratio,
    )
    return Q_(bend + np.abs(thermal), "Pa").to("MPa")


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="closeout_hoop_equilibrium",
        citations=(
            ROARK_2002.model_copy(
                update={
                    "locator": "Table 13.1 case 1a, thin cylinder sigma_2 = q R / t from half-ring "
                    "equilibrium; applied to a section through a channel (unchecked)"
                }
            ),
        ),
    ),
    fidelity=Fidelity.L0,
    inputs={
        "coolant_pressure_profile": "[pressure]",
        "gas_static_pressure_profile": "[pressure]",
        "cooling_wall_radius": "[length]",
        "liner_thickness": "[length]",
        "channel_height": "[length]",
        "wall_thickness": "[length]",
    },
    output="[pressure]",
    assumptions=(
        _ELASTIC,
        "hoop force p_g r + p_co h at a section through a channel, all given to the closeout "
        "(the liner's tensile share with bonded ribs is not credited); ambient pressure ignored",
        "liner-closeout thermal mismatch hoop stress not computed",
    ),
)
def jacket_hoop_stress(
    coolant_pressure_profile: Quantity,
    gas_static_pressure_profile: Quantity,
    cooling_wall_radius: Quantity,
    liner_thickness: Quantity,
    channel_height: Quantity,
    wall_thickness: Quantity,
) -> Quantity:
    """(p_g r + p_co h) / t_o per segment."""
    t, h = liner_thickness.m_as("m"), channel_height.m_as("m")
    force = (
        gas_static_pressure_profile.m_as("Pa") * cooling_wall_radius.m_as("m")
        + coolant_pressure_profile.m_as("Pa") * h
    )
    return Q_(force / (wall_thickness.m_as("m") - t - h), "Pa").to("MPa")


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="liner_mid_surface_radius",
        citations=(SP_125.model_copy(update={"locator": "eq. (4-31) p. 109 (R, inner shell)"}),),
    ),
    fidelity=Fidelity.L0,
    inputs={"cooling_wall_radius": "[length]", "liner_thickness": "[length]"},
    output="[length]",
    assumptions=("thin shell: R taken at the liner mid-surface, gas-side radius + t/2",),
)
def liner_mid_radius(cooling_wall_radius: Quantity, liner_thickness: Quantity) -> Quantity:
    return Q_(cooling_wall_radius.m_as("m") + 0.5 * liner_thickness.m_as("m"), "m")


MODELS = (liner_mid_radius, liner_stress, liner_rib_span_stress, jacket_hoop_stress)

_HOT, _COLD = "hot_wall_temperature_profile", "coolant_wall_temperature_profile"
_TABLE = "sourced material table, linear interpolation between points; no extrapolation"
_KINDS = {  # kind -> (table property, inputs, output, assumption)
    "liner_yield_strength": (
        "yield_strength",
        (_HOT, _COLD),
        "[pressure]",
        "liner yield at the liner mean temperature (T_wg + T_wc) / 2; SP-125 Sample Calc 4-4 "
        "takes F_ty at the cooler coolant-side wall temperature",
    ),
    "closeout_yield_strength": (
        "yield_strength",
        (_COLD,),
        "[pressure]",
        "closeout yield at the coolant-side wall temperature (hotter than the closeout)",
    ),
    "thermal_expansion": (
        "thermal_strain",
        (_HOT, _COLD),
        "1 / [temperature]",
        "mean coefficient over the liner (eps(T_wg) - eps(T_wc)) / (T_wg - T_wc); the table "
        "segment slope where the drop is under 1 K",
    ),
}


def _compute(kind: str, table: Any, t: dict[str, Quantity]) -> Quantity:
    if kind == "closeout_yield_strength":
        return table.at(t[_COLD])  # type: ignore[no-any-return]
    th, tc = t[_HOT].m_as("K"), t[_COLD].m_as("K")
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


_INPUT_KEYS = (
    "elastic_modulus",
    "poisson_ratio",
    "safety_factor",
    "thermal_expansion",
    "yield_strength",
    "yield_strength_temperature",
)


def design_structure(d: Design, spec: RocketEngineSpec) -> None:
    """Put the stress inputs, allowables and profiles on the card (cooled bell + ``structure``)."""
    nz = spec.nozzle
    cooling = nz.cooling if isinstance(nz, BellNozzle) else None
    st = cooling.structure if cooling else None
    if cooling is None or st is None:
        d.not_computed("structure", "no cooling.structure section in the spec (Phase 5)")
        return
    g = d.graph
    for key in _INPUT_KEYS:
        raw = getattr(st, key)
        if raw is not None:
            d.put(key, g.spec_input(key, raw if hasattr(raw, "units") else Q_(raw, "")))
    card = d.card
    if not isinstance(card.get(_HOT), Value):
        d.not_computed("structure", "needs the cooling march profiles; cooling not computed")
        return

    def v(key: str) -> Value:
        value = card[key]
        assert isinstance(value, Value)
        return value

    t_o: Quantity = (
        v("wall_thickness").quantity
        - v("liner_thickness_profile").quantity
        - v("channel_height_profile").quantity
    )
    if t_o.m.min() <= 0:
        d.not_computed("structure", "no jacket left outside the channels (see channels_fit_wall)")
        return
    table_keys = {
        "thermal_expansion_profile": "thermal_expansion" if st.thermal_expansion is None else "",
        "liner_yield_strength_profile": "liner_yield_strength" if st.yield_strength is None else "",
        "closeout_yield_strength_profile": (
            "closeout_yield_strength" if st.yield_strength is None else ""
        ),
    }
    try:
        for key, kind in table_keys.items():
            if kind:
                fn = material_model(cooling.material, kind)
                args: dict[str, Any] = {n: v(n) for n in get_model_info(fn).inputs}
                d.put(key, g.evaluate(fn, **args))
    except MaterialError as exc:
        d.not_computed("structure", f"wall material data: {exc}")
        return
    alpha = "thermal_expansion" if st.thermal_expansion is not None else "thermal_expansion_profile"
    liner_keys = (
        "coolant_pressure_profile",
        "gas_static_pressure_profile",
        "channel_width_profile",
        _HOT,
        _COLD,
        "elastic_modulus",
        "poisson_ratio",
    )
    liner_args: dict[str, Any] = {k: v(k) for k in liner_keys} | {
        "thermal_expansion": v(alpha),
        "liner_thickness": v("liner_thickness_profile"),  # per segment (cooling stations)
    }
    d.put("liner_stress_profile", g.evaluate(liner_rib_span_stress, **liner_args))
    jacket_keys = (
        "coolant_pressure_profile",
        "gas_static_pressure_profile",
        "cooling_wall_radius",
        "wall_thickness",
    )
    jacket_args: dict[str, Any] = {k: v(k) for k in jacket_keys} | {
        "liner_thickness": v("liner_thickness_profile"),
        "channel_height": v("channel_height_profile"),
    }
    d.put("jacket_hoop_stress_profile", g.evaluate(jacket_hoop_stress, **jacket_args))
    sourced = [
        name
        for name, given in (
            ("yield strength", st.yield_strength),
            ("thermal expansion", st.thermal_expansion),
        )
        if given is None
    ]
    d.assumptions += [
        "structure: elastic modulus, Poisson's ratio and the safety factor are user-supplied "
        "(no cited source yet)"
        + (
            f"; {' and '.join(sourced)} from the {cooling.material!r} table at temperature"
            if sourced
            else ""
        )
        + ("; yield strength and its temperature are user overrides" if st.yield_strength else "")
        + ("; thermal expansion is a user override" if st.thermal_expansion else ""),
        f"structure: {_ELASTIC}; liner = rib-span bending (fixed-fixed beam) plus the SP-125 "
        "thermal term; closeout carries the whole hoop force p_g r + p_co h of a section "
        "through a channel; liner-closeout thermal mismatch not computed",
    ]
