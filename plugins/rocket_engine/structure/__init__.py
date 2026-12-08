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
Jacket (outer closeout): "subjected only to the hoop stress induced by the coolant pressure"
(SP-125 p. 109), p_co R_o / t_o with R_o = r + t_liner + h_channel and t_o the wall left
outside the channels.

Elastic only. Not modelled: low-cycle fatigue, creep, buckling, rib stresses, stress
concentration at the rib fillet. Material values and the allowable are user-supplied spec inputs.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from madphy.core.design import Design
from madphy.core.provenance import Fidelity, Source, SourceKind, Value, model
from madphy.core.units import Q_, Quantity
from rocket_engine.references import ROARK_2002, SP_125
from rocket_engine.spec import BellNozzle, RocketEngineSpec

__all__ = [
    "MODELS",
    "design_structure",
    "jacket_hoop_stress",
    "liner_mid_radius",
    "liner_rib_span_stress",
    "liner_stress",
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
        name="jacket_hoop_stress",
        citations=(SP_125.model_copy(update={"locator": "p. 109 (coaxial shell, outer shell)"}),),
    ),
    fidelity=Fidelity.L0,
    inputs={
        "coolant_pressure_profile": "[pressure]",
        "cooling_wall_radius": "[length]",
        "liner_thickness": "[length]",
        "channel_height": "[length]",
        "wall_thickness": "[length]",
    },
    output="[pressure]",
    assumptions=(_ELASTIC, "jacket carries the full coolant pressure in hoop tension"),
)
def jacket_hoop_stress(
    coolant_pressure_profile: Quantity,
    cooling_wall_radius: Quantity,
    liner_thickness: Quantity,
    channel_height: Quantity,
    wall_thickness: Quantity,
) -> Quantity:
    """p_co R_o / t_o per segment."""
    t, h = liner_thickness.m_as("m"), channel_height.m_as("m")
    r_o = Q_(cooling_wall_radius.m_as("m") + t + h, "m")
    t_o = Q_(wall_thickness.m_as("m") - t - h, "m")
    s: Quantity = coolant_pressure_profile * r_o / t_o
    return s.to("MPa")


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

_INPUT_KEYS = (
    "elastic_modulus",
    "thermal_expansion",
    "poisson_ratio",
    "yield_strength",
    "yield_strength_temperature",
    "safety_factor",
)


def design_structure(d: Design, spec: RocketEngineSpec) -> None:
    """Put the stress inputs and profiles on the card (cooled bell with ``structure``)."""
    nz = spec.nozzle
    st = nz.cooling.structure if isinstance(nz, BellNozzle) and nz.cooling else None
    if st is None:
        d.not_computed("structure", "no cooling.structure section in the spec (Phase 5)")
        return
    g = d.graph
    for key in _INPUT_KEYS:
        raw = getattr(st, key)
        d.put(key, g.spec_input(key, raw if hasattr(raw, "units") else Q_(raw, "")))
    card = d.card
    if not isinstance(card.get("hot_wall_temperature_profile"), Value):
        d.not_computed("structure", "needs the cooling march profiles; cooling not computed")
        return

    def v(key: str) -> Value:
        value = card[key]
        assert isinstance(value, Value)
        return value

    t_o: Quantity = (
        v("wall_thickness").quantity - v("liner_thickness").quantity - v("channel_height").quantity
    )
    if t_o.m <= 0:
        d.not_computed("structure", "no jacket left outside the channels (see channels_fit_wall)")
        return
    liner_keys = (
        "coolant_pressure_profile",
        "gas_static_pressure_profile",
        "channel_width_profile",
        "liner_thickness",
        "hot_wall_temperature_profile",
        "coolant_wall_temperature_profile",
        "elastic_modulus",
        "thermal_expansion",
        "poisson_ratio",
    )
    d.put(
        "liner_stress_profile",
        g.evaluate(liner_rib_span_stress, **{k: v(k) for k in liner_keys}),  # type: ignore[arg-type]
    )
    jacket_keys = (
        "coolant_pressure_profile",
        "cooling_wall_radius",
        "liner_thickness",
        "channel_height",
        "wall_thickness",
    )
    d.put(
        "jacket_hoop_stress_profile",
        g.evaluate(jacket_hoop_stress, **{k: v(k) for k in jacket_keys}),  # type: ignore[arg-type]
    )
    d.assumptions += [
        "structure: elastic modulus, thermal expansion, Poisson's ratio, yield strength (and "
        "the temperature it applies up to) and the safety factor are user-supplied; MadPhy has "
        "no cited temperature-dependent allowables for the wall material yet",
        f"structure: {_ELASTIC}; liner = rib-span bending (fixed-fixed beam) plus the SP-125 "
        "thermal term, no rib hoop support credited to the liner; the closeout carries the full "
        "coolant pressure in hoop tension",
    ]
