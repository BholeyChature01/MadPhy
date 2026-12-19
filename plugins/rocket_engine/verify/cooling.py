"""Regenerative cooling checks: march completion, wall temperatures, pressure and channels."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from madphy.core.design import Design
from madphy.core.provenance import NotComputed
from madphy.core.units import Q_
from madphy.core.verification import (
    Outcome,
)
from rocket_engine.cooling import MARCH_FAILED, channel_widths
from rocket_engine.verify.common import value


def _no_cooling(design: Design) -> Outcome | None:
    if "channel_count" not in design.card:
        return Outcome(passed=None, message="no cooling section on this design")
    if value(design, "max_hot_wall_temperature") is None:
        return Outcome(passed=None, message="cooling march not computed (see 'cooling')")
    return None


def temperature_margin(value_key: str, limit_key: str, what: str) -> Callable[[Design], Outcome]:
    def fn(design: Design) -> Outcome:
        if skip := _no_cooling(design):
            return skip
        v, lim = value(design, value_key), value(design, limit_key)
        assert v is not None and lim is not None
        t, tl = float(v.quantity.m_as("K")), float(lim.quantity.m_as("K"))
        msg = f"max {what} {t:.0f} K vs user limit {tl:.0f} K"
        ok = t < tl
        boiling = value(design, "cooling_boiling_segments")
        if limit_key == "coolant_wall_temperature_limit" and boiling is not None:
            nb = round(float(boiling.quantity.m))
            msg += f"; {nb} segment(s) with T_wc at or above the coolant saturation temperature"
            ok = ok and nb == 0
        return Outcome(passed=ok, message=msg, measured=v.quantity, limit=f"< {tl:.0f} K")

    return fn


def cooling_computed(design: Design) -> Outcome:
    if "channel_count" not in design.card:
        return Outcome(passed=None, message="no cooling section on this design")
    entry = design.card.get("cooling")
    if isinstance(entry, NotComputed):
        failed = entry.reason.startswith(MARCH_FAILED)
        return Outcome(passed=False if failed else None, message=entry.reason)
    return Outcome(passed=True, message="cooling march computed")


def outlet_pressure(design: Design) -> Outcome:
    if skip := _no_cooling(design):
        return skip
    po, pc = value(design, "coolant_outlet_pressure"), value(design, "chamber_pressure")
    assert po is not None and pc is not None
    a, b = float(po.quantity.m_as("bar")), float(pc.quantity.m_as("bar"))
    return Outcome(
        passed=a > b,
        message=(
            f"coolant outlet {a:.2f} bar vs chamber {b:.2f} bar (with an injector section, "
            "fuel_injection_pressure_available also checks the injector pressure drop)"
        ),
        measured=po.quantity,
        limit="> chamber pressure",
    )


def channel_width(design: Design) -> Outcome:
    if "channel_count" not in design.card:
        return Outcome(passed=None, message="no cooling section on this design")
    layout = channel_widths(design)
    i = int(np.argmin(layout.width))
    w, x = layout.width[i] * 1e3, layout.x[i] * 1e3
    return Outcome(
        passed=w > 0.0,
        message=f"narrowest channel {w:.3g} mm at x = {x:.1f} mm (2 pi (r + t_w) / N - rib width)",
        measured=Q_(w, "mm"),
    )


def channels_fit(design: Design) -> Outcome:
    if "channel_count" not in design.card:
        return Outcome(passed=None, message="no cooling section on this design")
    keys = ("channel_station_liner_thickness", "channel_station_height", "wall_thickness")
    tl, h, wt = (value(design, k) for k in keys)
    assert tl is not None and h is not None and wt is not None
    need = float((tl.quantity.m_as("mm") + h.quantity.m_as("mm")).max())
    wall = float(wt.quantity.m_as("mm"))
    return Outcome(
        passed=need < wall,
        message=(
            f"max liner + channel height {need:.3g} mm vs wall thickness {wall:.3g} mm "
            "(the rest is the outer closeout)"
        ),
        measured=Q_(need, "mm"),
    )


def correlation_validity(design: Design) -> Outcome:
    if skip := _no_cooling(design):
        return skip
    keys = {
        "cooling_correlation_range_segments": "outside the Gnielinski range",
        "cooling_laminar_segments": "laminar (Re < 2300)",
        "cooling_conductivity_clamped_segments": "wall T outside the material table",
    }
    counts = {}
    for k in keys:
        v = value(design, k)
        assert v is not None
        counts[k] = round(float(v.quantity.m))
    bad = [f"{counts[k]} segment(s) {what}" for k, what in keys.items() if counts[k]]
    return Outcome(
        passed=not bad,
        message="; ".join(bad) if bad else "all segments inside the correlation and table ranges",
    )
