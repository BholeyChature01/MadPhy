"""Nozzle designers. ``DESIGNERS[spec.nozzle.type]`` puts one nozzle type on the design card.

Every designer receives the same sized inputs and puts the common outputs (``nozzle_contour_x``,
``nozzle_contour_r``, ``nozzle_length``, ``exit_radius``, ``throat_radius``) plus its own.
Adding a nozzle type = one designer here + one spec model in ``rocket_engine.spec``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from madphy.core.design import Design
from madphy.core.provenance import Value
from rocket_engine.nozzle.bell import (
    BELL_MODELS,
    bell_length_fraction,
    reference_cone_length,
    throat_radius,
)

__all__ = ["DESIGNERS", "NozzleInputs"]


@dataclass(frozen=True)
class NozzleInputs:
    """Sized quantities every nozzle designer starts from (all already on the card)."""

    throat_area: Value
    area_ratio: Value
    throat_gamma: Value


def design_bell(d: Design, v: NozzleInputs) -> None:
    g = d.graph
    out = {
        key: g.evaluate(
            fn, throat_area=v.throat_area, area_ratio=v.area_ratio, throat_gamma=v.throat_gamma
        )
        for key, fn in BELL_MODELS.items()
    }
    for key, value in out.items():
        d.put(key, value)
    d.put("throat_radius", g.evaluate(throat_radius, throat_area=v.throat_area))
    cone = g.evaluate(reference_cone_length, throat_area=v.throat_area, area_ratio=v.area_ratio)
    d.put("reference_cone_length", cone)
    d.put(
        "bell_length_fraction",
        g.evaluate(
            bell_length_fraction, nozzle_length=out["nozzle_length"], reference_cone_length=cone
        ),
    )


DESIGNERS: dict[str, Callable[[Design, NozzleInputs], None]] = {"bell": design_bell}
