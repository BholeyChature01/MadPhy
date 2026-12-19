"""Printed assembly checks: feature fit and the additive manufacturing rules."""

from __future__ import annotations

from collections.abc import Callable

from madphy.core.design import Design
from madphy.core.errors import GeometryError
from madphy.core.units import Q_
from madphy.core.verification import (
    Outcome,
)
from madphy.manufacturing import Features
from rocket_engine.geometry.layout import VARYING_STATIONS, has_assembly, layout


def assembly_fit(design: Design) -> Outcome:
    if not has_assembly(design):
        return Outcome(passed=None, message="no assembly section on this design")
    try:
        lay = layout(design)
    except GeometryError as e:
        return Outcome(passed=False if VARYING_STATIONS in str(e) else None, message=str(e))
    name, worst = min(lay.clearances.items(), key=lambda kv: kv[1])
    bad = [k for k, v in lay.clearances.items() if v < 0]
    return Outcome(
        passed=not bad,
        message=(
            f"smallest clearance {worst:.3g} mm ({name})"
            + (f"; overlapping: {', '.join(bad)}" if bad else "")
            + f"; coolant ring / channel flow area {lay.ring_area_ratio:.3g} (no cited criterion)"
        ),
        measured=Q_(worst, "mm"),
    )


def am_features(rules: str) -> Callable[[Design], Features | None]:
    """The layout's features when the spec's assembly names ``rules``, else None (N/A)."""

    def fn(design: Design) -> Features | None:
        asm = getattr(design.spec, "assembly", None)
        if asm is None or asm.manufacturing_rules != rules:
            return None
        try:
            return layout(design).features if has_assembly(design) else None
        except GeometryError:
            return None

    return fn
