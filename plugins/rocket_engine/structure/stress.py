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

from typing import Any

import numpy as np

from madphy.core.provenance import (
    Fidelity,
    Source,
    SourceKind,
    model,
)
from madphy.core.units import Q_, Quantity
from rocket_engine.references import ROARK_2002, SP_125

ELASTIC = "linear elastic; no fatigue, creep or buckling"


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
        citations=(SP_125.at("eq. (4-31) p. 109; eq. (4-19)"),),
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
        ELASTIC,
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
        citations=(ROARK_2002, SP_125.at("eq. (4-31) thermal term")),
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
        ELASTIC,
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
            ROARK_2002.at(
                "Table 13.1 case 1a, thin cylinder sigma_2 = q R / t from half-ring "
                "equilibrium; applied to a section through a channel (unchecked)"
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
        ELASTIC,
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
        citations=(SP_125.at("eq. (4-31) p. 109 (R, inner shell)"),),
    ),
    fidelity=Fidelity.L0,
    inputs={"cooling_wall_radius": "[length]", "liner_thickness": "[length]"},
    output="[length]",
    assumptions=("thin shell: R taken at the liner mid-surface, gas-side radius + t/2",),
)
def liner_mid_radius(cooling_wall_radius: Quantity, liner_thickness: Quantity) -> Quantity:
    return Q_(cooling_wall_radius.m_as("m") + 0.5 * liner_thickness.m_as("m"), "m")


MODELS = (liner_mid_radius, liner_stress, liner_rib_span_stress, jacket_hoop_stress)
