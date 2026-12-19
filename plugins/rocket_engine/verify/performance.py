"""Performance consistency checks."""

from __future__ import annotations

from madphy.core.design import Design
from madphy.core.provenance import NotComputed
from madphy.core.verification import (
    Outcome,
)

C_STAR_TOLERANCE = 0.01


def c_star_consistency(design: Design) -> Outcome:
    cea, ideal = (
        design.card["characteristic_velocity"],
        design.card["characteristic_velocity_ideal"],
    )
    if isinstance(cea, NotComputed) or isinstance(ideal, NotComputed):
        return Outcome(passed=None, message="c* not computed")
    dev = float(((ideal.quantity - cea.quantity) / cea.quantity).to("").magnitude)
    return Outcome(
        passed=abs(dev) <= C_STAR_TOLERANCE,
        message=(
            f"ideal-gas c* {ideal.quantity.to('m/s'):.1f~P} vs CEA c* "
            f"{cea.quantity.to('m/s'):.1f~P}: deviation {dev:+.3%} (tolerance "
            f"{C_STAR_TOLERANCE:.0%})"
        ),
        measured=ideal.quantity,
        limit=f"within {C_STAR_TOLERANCE:.0%} of CEA c*",
        margin=C_STAR_TOLERANCE - abs(dev),
    )
