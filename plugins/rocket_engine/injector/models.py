"""Injector models: orifice area, velocity and choking from the real-fluid orifice flow, and the
manifold, hole and momentum-ratio relations of NASA SP-125.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from madphy.core.provenance import Fidelity, ModelFunction, Source, SourceKind, model
from madphy.core.units import Q_, Quantity
from rocket_engine.cooling.coolant import coolant_for
from rocket_engine.injector.orifice import OrificeFlow, orifice_mass_flux
from rocket_engine.references import COOLPROP_2014, SP_125, TP_2862
from rocket_engine.thermochem import cea_rocket as cr


def _sp125(name: str, locator: str) -> Source:
    return Source(
        kind=SourceKind.EQUATION,
        name=name,
        citations=(SP_125.at(locator),),
    )


_ORIFICE_SRC = Source(
    kind=SourceKind.EQUATION,
    name="isentropic_real_fluid_orifice",
    citations=(
        SP_125.at("eq. (1-10) p. 5 (energy); eqs. (4-39), (4-40) pp. 128 (orifice)"),
        COOLPROP_2014,
    ),
)


ORIFICE_INPUTS = {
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


def orifice_flow(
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
        inputs=ORIFICE_INPUTS,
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
    f = orifice_flow(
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
    f = orifice_flow(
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
    f = orifice_flow(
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
        citations=(TP_2862.at("p. 6 and Fig. 4 (O-F-O triplet)"),),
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
