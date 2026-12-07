"""Pressure-fed feed budget (Phase 5, L0): required tank pressure per propellant.

A pressure schedule is a sum of losses from the chamber back to the source, as in NASA SP-125
Table 3-3 (A-2 engine: injector-end pressure + injector + dome/jacket + line + valve +
calibration orifice = pump discharge). Here the source is a tank:
    oxidizer:       p_tank = p_manifold,o + dp_line,o
    fuel, cooled:   p_tank = p_jacket_inlet + dp_line,f   (jacket outlet >= p_manifold,f is
                    checked by fuel_injection_pressure_available)
    fuel, uncooled: p_tank = p_manifold,f + dp_line,f
Line and valve losses are lumped, user-supplied values. Not modelled: pressurant, tank sizing,
start transients.
"""

from __future__ import annotations

from madphy.core.design import Design
from madphy.core.provenance import Fidelity, Source, SourceKind, Value, model
from madphy.core.units import Quantity
from rocket_engine.references import SP_125
from rocket_engine.spec import RocketEngineSpec

__all__ = ["MODELS", "design_feed", "tank_pressure"]


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="feed_pressure_schedule",
        citations=(SP_125.model_copy(update={"locator": "Table 3-3 p. 70 (pressure schedule)"}),),
    ),
    fidelity=Fidelity.L0,
    inputs={"downstream_pressure": "[pressure]", "line_pressure_drop": "[pressure]"},
    output="[pressure]",
    assumptions=("steady flow; line and valve losses lumped into one user-supplied drop",),
)
def tank_pressure(downstream_pressure: Quantity, line_pressure_drop: Quantity) -> Quantity:
    """p_tank = p_downstream + dp_line (one step of the SP-125 Table 3-3 schedule)."""
    return (downstream_pressure + line_pressure_drop).to("bar")


MODELS = (tank_pressure,)


def design_feed(d: Design, spec: RocketEngineSpec) -> None:
    """Put the feed inputs and required tank pressures on the card (spec with ``feed``)."""
    feed = spec.feed
    if feed is None:
        d.not_computed("feed", "no feed section in the spec (Phase 5 pressure-fed budget)")
        return
    if not isinstance(d.card.get("fuel_manifold_pressure"), Value):
        d.not_computed("feed", "needs the injector manifold pressures; injector not computed")
        return
    g = d.graph
    cooled = isinstance(d.card.get("coolant_inlet_pressure"), Value)
    for s, line, limit in (
        ("fuel", feed.fuel_line_pressure_drop, feed.fuel_tank_pressure_limit),
        ("oxidizer", feed.oxidizer_line_pressure_drop, feed.oxidizer_tank_pressure_limit),
    ):
        dp = g.spec_input(f"{s}_line_pressure_drop", line)
        d.put(f"{s}_line_pressure_drop", dp)
        d.put(f"{s}_tank_pressure_limit", g.spec_input(f"{s}_tank_pressure_limit", limit))
        down = d.card[
            "coolant_inlet_pressure" if s == "fuel" and cooled else f"{s}_manifold_pressure"
        ]
        assert isinstance(down, Value)
        d.put(
            f"{s}_tank_pressure",
            g.evaluate(tank_pressure, downstream_pressure=down, line_pressure_drop=dp),
        )
    d.assumptions += [
        "feed: pressure-fed; line/valve losses and tank pressure limits are user-supplied; "
        "pressurant, tank sizing and start transients are not modelled",
    ]
