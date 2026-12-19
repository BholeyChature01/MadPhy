"""Injector sizing (Phase 5): O-F-O triplet, isentropic real-fluid orifice flow (L1).

Per side the spec gives the pressure drop (sizing target) and the discharge coefficient; the
total hole area is m_dot / G with G from ``orifice.orifice_mass_flux``. The manifold sits at
(p_c)_i + dp (NASA SP-125 eq. 4-44); (p_c)_i is the CEA finite-area-combustor injector-face
pressure. Fuel from a cooling jacket reaches the manifold through a calibration orifice
(SP-125 Table 3-3), i.e. at the jacket-outlet enthalpy; uncooled propellants enter at their
spec temperature.
"""

from __future__ import annotations

from typing import Any

from madphy.core.design import Design
from madphy.core.provenance import Value
from madphy.core.units import Q_
from rocket_engine.cooling.coolant import CoolantError
from rocket_engine.injector.models import (
    ORIFICE_INPUTS,
    hole_diameter,
    injection_area,
    injection_velocity,
    injector_choked,
    manifold_pressure,
    momentum_ratio,
    orifice_flow,
    pressure_margin,
    triplet_oxidizer_hole_count,
)
from rocket_engine.spec import BellNozzle, RocketEngineSpec
from rocket_engine.thermochem import cea_rocket as cr

INJECTOR_FAILED = "injector sizing failed"


"""Prefix of the 'injector' not-computed reason when sizing itself fails (a design failure)."""


def design_injector(d: Design, spec: RocketEngineSpec, cea_args: dict[str, Any]) -> None:
    """Put the injector inputs and sizing on the card (spec with an ``injector`` section)."""
    inj = spec.injector
    if inj is None:
        d.not_computed("injector", "no injector section in the spec (Phase 5)")
        return
    if not isinstance(spec.nozzle, BellNozzle):
        d.not_computed("injector", "needs a chamber contraction ratio: bell nozzles only for now")
        return
    cooled = spec.nozzle.cooling is not None
    if cooled and not isinstance(d.card.get("coolant_outlet_temperature"), Value):
        d.not_computed("injector", "needs the coolant outlet state, and cooling was not computed")
        return

    g = d.graph
    card = d.card

    def v(key: str) -> Value:
        value = card[key]
        assert isinstance(value, Value)
        return value

    def put(key: str, value: Value) -> Value:
        d.put(key, value)
        return value

    chamber: dict[str, Any] = {
        k: v(k)
        for k in ("fuel_temperature", "oxidizer_temperature", "mixture_ratio", "chamber_pressure")
    }
    names = {"fuel": cea_args["fuel"], "oxidizer": cea_args["oxidizer"]}
    pi = put(
        "injector_end_pressure",
        g.evaluate(
            cr.INJECTOR_END_PRESSURE, **chamber, contraction_ratio=v("contraction_ratio"), **names
        ),
    )
    n = put(
        "injector_element_count", g.spec_input("injector_element_count", Q_(inj.element_count, ""))
    )
    side: dict[str, dict[str, Any]] = {}
    for s, dp, cd in (
        ("fuel", inj.fuel_pressure_drop, inj.fuel_discharge_coefficient),
        ("oxidizer", inj.oxidizer_pressure_drop, inj.oxidizer_discharge_coefficient),
    ):
        dpv = put(f"{s}_injector_pressure_drop", g.spec_input(f"{s}_injector_pressure_drop", dp))
        cdv = put(
            f"{s}_discharge_coefficient", g.spec_input(f"{s}_discharge_coefficient", Q_(cd, ""))
        )
        pm = put(
            f"{s}_manifold_pressure",
            g.evaluate(manifold_pressure, injector_end_pressure=pi, pressure_drop=dpv),
        )
        if s == "fuel" and cooled:
            supply = (v("coolant_outlet_temperature"), v("coolant_outlet_pressure"))
            put(
                "fuel_pressure_margin",
                g.evaluate(pressure_margin, supply_pressure=supply[1], manifold_pressure=pm),
            )
        else:
            supply = (v(f"{s}_temperature"), pm)
        side[s] = {
            "mass_flow": v(f"{s}_mass_flow"),
            "supply_temperature": supply[0],
            "supply_pressure": supply[1],
            "manifold_pressure": pm,
            "injector_end_pressure": pi,
            "discharge_coefficient": cdv,
            "propellant": names[s],
        }
    try:
        for a in side.values():
            orifice_flow(
                a["propellant"], *(a[k].quantity for k in ORIFICE_INPUTS if k != "mass_flow")
            )
    except (CoolantError, ValueError) as exc:
        d.not_computed("injector", f"{INJECTOR_FAILED}: {exc}")
        return

    holes = {"fuel": n, "oxidizer": put(
        "oxidizer_hole_count", g.evaluate(triplet_oxidizer_hole_count, element_count=n)
    )}  # fmt: skip
    velocity: dict[str, Value] = {}
    for s, a in side.items():
        area = put(f"{s}_injection_area", g.evaluate(injection_area, **a))
        put(
            f"{s}_hole_diameter",
            g.evaluate(hole_diameter, injection_area=area, hole_count=holes[s]),
        )
        velocity[s] = put(f"{s}_injection_velocity", g.evaluate(injection_velocity, **a))
        put(f"{s}_injector_choked", g.evaluate(injector_choked, **a))
    put(
        "injection_momentum_ratio",
        g.evaluate(
            momentum_ratio,
            oxidizer_mass_flow=v("oxidizer_mass_flow"),
            oxidizer_injection_velocity=velocity["oxidizer"],
            fuel_mass_flow=v("fuel_mass_flow"),
            fuel_injection_velocity=velocity["fuel"],
        ),
    )
    d.assumptions += [
        "injector: O-F-O triplet; element count, pressure drops and discharge coefficients are "
        "user-supplied inputs (SP-125: Cd is found by water-flow test)",
        "injector: manifold distribution, face cooling, element spacing and impingement geometry "
        "are not designed yet (Phase 6)",
        *(
            [
                "injector: fuel reaches the manifold from the cooling jacket through a calibration "
                "orifice at the jacket-outlet enthalpy; the excess pressure is fuel_pressure_margin"
            ]
            if cooled
            else []
        ),
    ]
