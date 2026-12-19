"""Put the structure inputs, allowables and stress profiles on the design card."""

from __future__ import annotations

from typing import Any

from madphy.core.design import Design
from madphy.core.provenance import (
    Value,
    get_model_info,
)
from madphy.core.units import Q_, Quantity
from madphy.materials import MaterialError
from rocket_engine.spec import BellNozzle, RocketEngineSpec
from rocket_engine.structure.material_models import COLD_PROFILE, HOT_PROFILE, material_model
from rocket_engine.structure.stress import ELASTIC, jacket_hoop_stress, liner_rib_span_stress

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
    if not isinstance(card.get(HOT_PROFILE), Value):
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
        HOT_PROFILE,
        COLD_PROFILE,
        "elastic_modulus",
        "poisson_ratio",
    )
    liner_args: dict[str, Any] = {k: v(k) for k in liner_keys} | {
        "thermal_expansion": v(alpha),
        "liner_thickness": v("liner_thickness_profile"),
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
        f"structure: {ELASTIC}; liner = rib-span bending (fixed-fixed beam) plus the SP-125 "
        "thermal term; closeout carries the whole hoop force p_g r + p_co h of a section "
        "through a channel; liner-closeout thermal mismatch not computed",
    ]
