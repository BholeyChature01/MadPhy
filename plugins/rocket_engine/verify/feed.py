"""Feed system checks: injection pressure and the tank pressure budget."""

from __future__ import annotations

from madphy.core.design import Design
from madphy.core.provenance import NotComputed
from madphy.core.verification import (
    Outcome,
)
from rocket_engine.verify.common import skipped, value
from rocket_engine.verify.injector import SIDES, side_values


def fuel_pressure_available(design: Design) -> Outcome:
    if skip := skipped(design, "injection_momentum_ratio", "injector"):
        return skip
    m = value(design, "fuel_pressure_margin")
    if m is None:
        return Outcome(passed=None, message="fuel is not regeneratively cooled")
    bar = float(m.quantity.m_as("bar"))
    return Outcome(
        passed=bar >= 0.0,
        message=(
            f"coolant outlet minus fuel manifold pressure = {bar:+.2f} bar"
            + (" (dropped across a calibration orifice)" if bar >= 0 else ": the jacket is short")
        ),
        measured=m.quantity,
        limit=">= 0 bar",
    )


def tank_budget(design: Design) -> Outcome:
    need = {s: value(design, f"{s}_tank_pressure") for s in SIDES}
    if any(v is None for v in need.values()):
        entry = design.card.get("feed")
        return Outcome(
            passed=None, message=entry.reason if isinstance(entry, NotComputed) else "no feed"
        )
    req = side_values(design, "{}_tank_pressure", "bar")
    lim = side_values(design, "{}_tank_pressure_limit", "bar")
    short = [s for s in SIDES if req[s] > lim[s]]
    return Outcome(
        passed=not short,
        message="; ".join(f"{s} tank needs {req[s]:.2f} bar (limit {lim[s]:.2f})" for s in SIDES)
        + (f": {' and '.join(short)} over the limit" if short else ""),
    )
