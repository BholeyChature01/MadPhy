"""Injector sizing (Phase 5): O-F-O triplet, isentropic real-fluid orifice flow (L1).

Per side the spec gives the pressure drop (sizing target) and the discharge coefficient; the
total hole area is m_dot / G with G from ``orifice.orifice_mass_flux``. The manifold sits at
(p_c)_i + dp (NASA SP-125 eq. 4-44); (p_c)_i is the CEA finite-area-combustor injector-face
pressure. Fuel from a cooling jacket reaches the manifold through a calibration orifice
(SP-125 Table 3-3), i.e. at the jacket-outlet enthalpy; uncooled propellants enter at their
spec temperature.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from madphy.core.design import Design
from madphy.core.provenance import Fidelity, ModelFunction, Source, SourceKind, Value, model
from madphy.core.units import Q_, Quantity
from rocket_engine.cooling.coolant import CoolantError, coolant_for
from rocket_engine.injector.orifice import OrificeFlow, orifice_mass_flux
from rocket_engine.references import COOLPROP_2014, SP_125, TP_2862
from rocket_engine.spec import BellNozzle, RocketEngineSpec
from rocket_engine.thermochem import cea_rocket as cr

__all__ = [
    "INJECTOR_FAILED",
    "MODELS",
    "design_injector",
    "hole_diameter",
    "injection_area",
    "injection_velocity",
    "injector_choked",
    "manifold_pressure",
    "momentum_ratio",
    "pressure_margin",
    "triplet_oxidizer_hole_count",
]

INJECTOR_FAILED = "injector sizing failed"
"""Prefix of the 'injector' not-computed reason when sizing itself fails (a design failure)."""


def _sp125(name: str, locator: str) -> Source:
    return Source(
        kind=SourceKind.EQUATION,
        name=name,
        citations=(SP_125.model_copy(update={"locator": locator}),),
    )


_ORIFICE_SRC = Source(
    kind=SourceKind.EQUATION,
    name="isentropic_real_fluid_orifice",
    citations=(
        SP_125.model_copy(
            update={"locator": "eq. (1-10) p. 5 (energy); eqs. (4-39), (4-40) pp. 128 (orifice)"}
        ),
        COOLPROP_2014,
    ),
)
_ORIFICE_INPUTS = {
    "mass_flow": "[mass] / [time]",
    "supply_temperature": "[temperature]",
    "supply_pressure": "[pressure]",
    "manifold_pressure": "[pressure]",
    "injector_end_pressure": "[pressure]",
    "discharge_coefficient": "[]",
}
_ORIFICE_ASSUMPTIONS = (
    "isentropic expansion from the manifold (zero velocity) to the injector-face pressure; the "
    "discharge coefficient carries all losses and jet contraction",
    "manifold enthalpy = supply enthalpy (adiabatic throttling from the supply pressure)",
    "single-phase flow; flashing raises",
)


def _flow(
    propellant: str,
    supply_t: Quantity,
    supply_p: Quantity,
    p_m: Quantity,
    p_i: Quantity,
    cd: Quantity,
) -> OrificeFlow:
    c = coolant_for(propellant)
    h = c.enthalpy(supply_t.m_as("K"), supply_p.m_as("Pa"))
    return orifice_mass_flux(c.fluid, p_m.m_as("Pa"), h, p_i.m_as("Pa"), cd.m_as(""))


def _orifice_model(
    output: str,
) -> Callable[[Callable[..., Quantity]], ModelFunction[...]]:
    return model(
        source=_ORIFICE_SRC,
        fidelity=Fidelity.L1,
        inputs=_ORIFICE_INPUTS,
        options=("propellant",),
        output=output,
        assumptions=_ORIFICE_ASSUMPTIONS,
    )


@_orifice_model("[area]")
def injection_area(
    mass_flow: Quantity,
    supply_temperature: Quantity,
    supply_pressure: Quantity,
    manifold_pressure: Quantity,
    injector_end_pressure: Quantity,
    discharge_coefficient: Quantity,
    propellant: str,
) -> Quantity:
    """Total hole area A = m_dot / G (SP-125 eq. 4-40 generalised to a compressible fluid)."""
    f = _flow(
        propellant, supply_temperature, supply_pressure, manifold_pressure,
        injector_end_pressure, discharge_coefficient,
    )  # fmt: skip
    return Q_(mass_flow.m_as("kg/s") / f.mass_flux, "m**2")


@_orifice_model("[velocity]")
def injection_velocity(
    mass_flow: Quantity,
    supply_temperature: Quantity,
    supply_pressure: Quantity,
    manifold_pressure: Quantity,
    injector_end_pressure: Quantity,
    discharge_coefficient: Quantity,
    propellant: str,
) -> Quantity:
    """Mean injection velocity V = m_dot / (rho A) = Cd v_e (SP-125 eq. 4-39)."""
    f = _flow(
        propellant, supply_temperature, supply_pressure, manifold_pressure,
        injector_end_pressure, discharge_coefficient,
    )  # fmt: skip
    return Q_(f.velocity, "m/s")


@_orifice_model("[]")
def injector_choked(
    mass_flow: Quantity,
    supply_temperature: Quantity,
    supply_pressure: Quantity,
    manifold_pressure: Quantity,
    injector_end_pressure: Quantity,
    discharge_coefficient: Quantity,
    propellant: str,
) -> Quantity:
    """1 if the orifice flow is choked (mass flux independent of chamber pressure), else 0."""
    f = _flow(
        propellant, supply_temperature, supply_pressure, manifold_pressure,
        injector_end_pressure, discharge_coefficient,
    )  # fmt: skip
    return Q_(float(f.choked), "")


@model(
    source=_sp125("injector_manifold_pressure", "eq. (4-44) p. 129"),
    fidelity=Fidelity.L0,
    inputs={"injector_end_pressure": "[pressure]", "pressure_drop": "[pressure]"},
    output="[pressure]",
    assumptions=("steady-state main stage; start transients (eq. 4-45) not included",),
)
def manifold_pressure(injector_end_pressure: Quantity, pressure_drop: Quantity) -> Quantity:
    """p_m = (p_c)_i + dp_i (SP-125 eq. 4-44)."""
    return (injector_end_pressure + pressure_drop).to("bar")


@model(
    source=_sp125("orifice_hole_diameter", "eq. (4-39) p. 128 (area); Sample Calc 4-8 p. 130"),
    fidelity=Fidelity.L0,
    inputs={"injection_area": "[area]", "hole_count": "[]"},
    output="[length]",
    assumptions=("equal circular holes",),
)
def hole_diameter(injection_area: Quantity, hole_count: Quantity) -> Quantity:
    """d = sqrt(4 A / (pi n))."""
    return Q_(math.sqrt(4.0 * injection_area.m_as("m**2") / (math.pi * hole_count.m_as(""))), "m")


@model(
    source=Source(
        kind=SourceKind.EQUATION,
        name="ofo_triplet_oxidizer_holes",
        citations=(TP_2862.model_copy(update={"locator": "p. 6 and Fig. 4 (O-F-O triplet)"}),),
    ),
    fidelity=Fidelity.L0,
    inputs={"element_count": "[]"},
    output="[]",
    assumptions=("O-F-O triplet: two oxidizer holes and one fuel hole per element",),
)
def triplet_oxidizer_hole_count(element_count: Quantity) -> Quantity:
    return Q_(2.0 * element_count.m_as(""), "")


@model(
    source=_sp125("injection_momentum_ratio", "eq. (4-42) p. 129"),
    fidelity=Fidelity.L0,
    inputs={
        "oxidizer_mass_flow": "[mass] / [time]",
        "oxidizer_injection_velocity": "[velocity]",
        "fuel_mass_flow": "[mass] / [time]",
        "fuel_injection_velocity": "[velocity]",
    },
    output="[]",
)
def momentum_ratio(
    oxidizer_mass_flow: Quantity,
    oxidizer_injection_velocity: Quantity,
    fuel_mass_flow: Quantity,
    fuel_injection_velocity: Quantity,
) -> Quantity:
    """R_m = (m_o V_o) / (m_f V_f) (SP-125 eq. 4-42)."""
    r: Quantity = (oxidizer_mass_flow * oxidizer_injection_velocity) / (
        fuel_mass_flow * fuel_injection_velocity
    )
    return r.to("")


@model(
    source=_sp125("feed_pressure_margin", "Table 3-3 p. 70 (calibration orifice in the schedule)"),
    fidelity=Fidelity.L0,
    inputs={"supply_pressure": "[pressure]", "manifold_pressure": "[pressure]"},
    output="[pressure]",
    assumptions=("a positive margin is dropped across a calibration orifice; negative = short",),
)
def pressure_margin(supply_pressure: Quantity, manifold_pressure: Quantity) -> Quantity:
    """Supply pressure available above the manifold pressure the injector needs."""
    return (supply_pressure - manifold_pressure).to("bar")


MODELS = (
    pressure_margin,
    cr.INJECTOR_END_PRESSURE,
    manifold_pressure,
    injection_area,
    injection_velocity,
    injector_choked,
    hole_diameter,
    triplet_oxidizer_hole_count,
    momentum_ratio,
)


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
    try:  # size both sides once (cached); a flashing or unsupported propellant is a failure
        for a in side.values():
            _flow(a["propellant"], *(a[k].quantity for k in _ORIFICE_INPUTS if k != "mass_flow"))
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
