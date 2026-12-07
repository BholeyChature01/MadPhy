"""Cylindrical combustion chamber with a conical convergent, sized from L* (L0 geometry).

L* = V_c / A_t (NASA SP-125 eq. (4-4), p. 86), where V_c is the volume between the injector
face and the throat plane, convergent included (SP-125 p. 88, Fig. 4-9). L*, the contraction
ratio A_c/A_t and the convergent half-angle are user-supplied spec inputs; this module only
turns them into lengths and radii:

    V_c    = L* A_t
    r_c    = r_t sqrt(A_c/A_t)
    L_conv = (r_c - r_t) / tan(alpha)                        (straight cone, sharp corners)
    V_conv = pi L_conv (r_c^2 + r_c r_t + r_t^2) / 3         (frustum)
    L_cyl  = (V_c - V_conv) / (pi r_c^2)

The frustum is the exact cone volume. SP-125 eq. (4-5) writes the same V_c as
A_t [L_c e_c + 1/3 sqrt(A_t/pi) cot(theta) (e_c^(1/3) - 1)] and calls it approximate; the exact
frustum gives e_c^(3/2) - 1 there (r_c = r_t sqrt(e_c)), which is what is used here.

L_cyl <= 0 means the inputs are inconsistent (the cone alone exceeds V_c); it is returned as
computed and the ``chamber_cylinder_positive`` check fails, so the report shows it.
"""

from __future__ import annotations

import math

from madphy.core.provenance import Fidelity, Source, SourceKind, model
from madphy.core.units import Quantity
from rocket_engine.references import SP_125

__all__ = [
    "chamber_radius",
    "chamber_volume",
    "convergent_length",
    "cylinder_length",
    "engine_length",
]

_SHAPE = ("cylindrical chamber + straight conical convergent, sharp corners (no fillets)",)


def _src(name: str, locator: str) -> Source:
    cite = SP_125.model_copy(update={"locator": locator})
    return Source(kind=SourceKind.EQUATION, name=name, citations=(cite,))


@model(
    source=_src("chamber_volume_from_l_star", "sec. 4.3, p. 86, eq. (4-4)"),
    fidelity=Fidelity.L0,
    inputs={"characteristic_length": "[length]", "throat_area": "[area]"},
    output="[volume]",
    assumptions=("V_c includes the convergent up to the throat (L* definition)",),
)
def chamber_volume(characteristic_length: Quantity, throat_area: Quantity) -> Quantity:
    """V_c = L* A_t."""
    return (characteristic_length * throat_area).to("m**3")


@model(
    source=_src(
        "chamber_radius_from_contraction_ratio", "p. 88, Fig. 4-9"
    ),
    fidelity=Fidelity.L0,
    inputs={"throat_radius": "[length]", "contraction_ratio": "[]"},
    output="[length]",
    assumptions=("circular cross-sections",),
)
def chamber_radius(throat_radius: Quantity, contraction_ratio: Quantity) -> Quantity:
    """r_c = r_t sqrt(A_c / A_t)."""
    rc: Quantity = throat_radius * contraction_ratio.m_as("") ** 0.5
    return rc.to("m")


@model(
    source=_src("conical_convergent_length", "p. 88, Fig. 4-9"),
    fidelity=Fidelity.L0,
    inputs={
        "chamber_radius": "[length]",
        "throat_radius": "[length]",
        "convergent_half_angle": "[]",
    },
    output="[length]",
    assumptions=_SHAPE,
)
def convergent_length(
    chamber_radius: Quantity, throat_radius: Quantity, convergent_half_angle: Quantity
) -> Quantity:
    """L_conv = (r_c - r_t) / tan(alpha)."""
    return ((chamber_radius - throat_radius) / math.tan(convergent_half_angle.m_as("rad"))).to("m")


@model(
    source=_src("chamber_cylinder_length", "p. 88, eq. (4-5), Fig. 4-9"),
    fidelity=Fidelity.L0,
    inputs={
        "chamber_volume": "[volume]",
        "chamber_radius": "[length]",
        "throat_radius": "[length]",
        "convergent_length": "[length]",
    },
    output="[length]",
    assumptions=_SHAPE,
)
def cylinder_length(
    chamber_volume: Quantity,
    chamber_radius: Quantity,
    throat_radius: Quantity,
    convergent_length: Quantity,
) -> Quantity:
    """L_cyl = (V_c - V_frustum) / (pi r_c^2); <= 0 flags inconsistent inputs (see module doc)."""
    rc, rt = chamber_radius, throat_radius
    frustum: Quantity = math.pi * convergent_length * (rc**2 + rc * rt + rt**2) / 3.0
    return ((chamber_volume - frustum) / (math.pi * rc**2)).to("m")


@model(
    source=_src("engine_length_sum", "p. 88, Fig. 4-9"),
    fidelity=Fidelity.L0,
    inputs={
        "cylinder_length": "[length]",
        "convergent_length": "[length]",
        "nozzle_length": "[length]",
    },
    output="[length]",
)
def engine_length(
    cylinder_length: Quantity, convergent_length: Quantity, nozzle_length: Quantity
) -> Quantity:
    """Injector face to nozzle exit: chamber cylinder + convergent + divergent."""
    total: Quantity = cylinder_length + convergent_length
    total = total + nozzle_length
    return total.to("m")
