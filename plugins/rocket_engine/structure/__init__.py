"""Liner and jacket stress (Phase 5, L0) at every cooling-march segment.

Liner (inner shell), NASA SP-125 eq. (4-31), p. 109, maximum compressive stress at the
gas-side surface:
    S_c = (p_co - p_g) R / t  +  E alpha q t / (2 (1 - nu) k)
with q t / k = T_wg - T_wc (SP-125 eq. 4-19, the same 1D conduction the march solves), so the
thermal term is E alpha (T_wg - T_wc) / (2 (1 - nu)). R is the liner mid-surface radius.
Jacket (outer closeout): "subjected only to the hoop stress induced by the coolant pressure"
(SP-125 p. 109), p_co R_o / t_o with R_o = r + t_liner + h_channel and t_o the wall left
outside the channels.

Elastic only. Not modelled: bending of the liner span between ribs, low-cycle fatigue, creep,
buckling. Material values and the allowable are user-supplied spec inputs.
"""

from __future__ import annotations

from madphy.core.design import Design
from madphy.core.provenance import Fidelity, Source, SourceKind, Value, model
from madphy.core.units import Q_, Quantity
from rocket_engine.references import SP_125
from rocket_engine.spec import BellNozzle, RocketEngineSpec

__all__ = ["MODELS", "design_structure", "jacket_hoop_stress", "liner_mid_radius", "liner_stress"]

_ELASTIC = "linear elastic, thin wall; no rib-span bending, fatigue, creep or buckling"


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
    dp: Quantity = coolant_pressure_profile - gas_static_pressure_profile
    dtw: Quantity = hot_wall_temperature_profile.to("K") - coolant_wall_temperature_profile.to("K")
    nu = poisson_ratio.m_as("")
    s: Quantity = dp * liner_radius_profile / liner_thickness + (
        elastic_modulus * thermal_expansion * dtw / (2.0 * (1.0 - nu))
    )
    return s.to("MPa")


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


MODELS = (liner_mid_radius, liner_stress, jacket_hoop_stress)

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
    rl = d.put(
        "liner_radius_profile",
        g.evaluate(
            liner_mid_radius,
            cooling_wall_radius=v("cooling_wall_radius"),
            liner_thickness=v("liner_thickness"),
        ),
    )
    assert isinstance(rl, Value)
    d.put(
        "liner_stress_profile",
        g.evaluate(
            liner_stress,
            coolant_pressure_profile=v("coolant_pressure_profile"),
            gas_static_pressure_profile=v("gas_static_pressure_profile"),
            liner_radius_profile=rl,
            liner_thickness=v("liner_thickness"),
            hot_wall_temperature_profile=v("hot_wall_temperature_profile"),
            coolant_wall_temperature_profile=v("coolant_wall_temperature_profile"),
            elastic_modulus=v("elastic_modulus"),
            thermal_expansion=v("thermal_expansion"),
            poisson_ratio=v("poisson_ratio"),
        ),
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
        f"structure: {_ELASTIC}; the liner is treated as a coaxial shell (SP-125 eq. 4-31), so "
        "rib support and rib-span bending are both ignored",
    ]
