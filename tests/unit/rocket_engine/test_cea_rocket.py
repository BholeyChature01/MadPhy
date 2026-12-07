"""CEA wrapper behaviour: LOX/RP-1 consistency, chemistry options, loud failures."""

from __future__ import annotations

import pytest

from madphy.core.units import Q_
from rocket_engine.gasdyn.nozzle_ideal import characteristic_velocity_ideal
from rocket_engine.thermochem import cea_rocket as c

KEROLOX = {
    "fuel_temperature": Q_(298.15, "K"),
    "oxidizer_temperature": Q_(90.17, "K"),
    "mixture_ratio": Q_(2.3, ""),
    "chamber_pressure": Q_(20.0, "bar"),
    "exit_pressure": Q_(1.0, "atm"),
    "fuel": "RP-1",
    "oxidizer": "O2(L)",
    "chemistry": "equilibrium",
}


def test_kerolox_solves_and_c_star_is_ideal_gas_consistent() -> None:
    tc = c.CHAMBER_TEMPERATURE.at_exit_pressure(**KEROLOX)
    c_star = c.CHARACTERISTIC_VELOCITY.at_exit_pressure(**KEROLOX)
    ideal = characteristic_velocity_ideal(
        c.CHAMBER_GAMMA.at_exit_pressure(**KEROLOX),
        c.CHAMBER_MOLAR_MASS.at_exit_pressure(**KEROLOX),
        tc,
    )
    assert tc.m_as("K") > 3000
    assert ideal.m_as("m/s") == pytest.approx(c_star.m_as("m/s"), rel=0.01)
    assert c.EXIT_MACH.at_exit_pressure(**KEROLOX).m > 1
    assert c.EXIT_PRESSURE.at_exit_pressure(**KEROLOX).m_as("atm") == pytest.approx(1.0, rel=1e-3)


def test_equilibrium_beats_frozen() -> None:
    eq = c.VACUUM_SPECIFIC_IMPULSE.at_exit_pressure(**KEROLOX)
    for frozen in ("frozen_chamber", "frozen_throat"):
        fr = c.VACUUM_SPECIFIC_IMPULSE.at_exit_pressure(**{**KEROLOX, "chemistry": frozen})
        assert fr < eq


def test_unknown_species_fails_loudly() -> None:
    with pytest.raises(c.ThermochemistryError, match="NOT-A-FUEL"):
        c.CHAMBER_TEMPERATURE.at_exit_pressure(**{**KEROLOX, "fuel": "NOT-A-FUEL"})


def test_bad_chemistry_option() -> None:
    with pytest.raises(ValueError, match="chemistry"):
        c.CHAMBER_TEMPERATURE.at_exit_pressure(**{**KEROLOX, "chemistry": "magic"})


def test_records_cea_version() -> None:
    info = c.CHAMBER_TEMPERATURE.at_exit_pressure.info
    assert info.source.library == "cea" and info.source.library_version


CHAMBER = {k: v for k, v in KEROLOX.items() if k not in ("exit_pressure", "chemistry")}


@pytest.mark.parametrize("fuel", ["RP-1", "CH4(L)"])
def test_chamber_transport_properties_are_physical(fuel: str) -> None:
    inp = {**CHAMBER, "fuel": fuel}
    if fuel == "CH4(L)":
        inp["fuel_temperature"] = Q_(111.0, "K")
    mu = c.CHAMBER_VISCOSITY(**inp).m_as("Pa*s")
    cp = c.CHAMBER_CP_FROZEN(**inp).m_as("J/(kg*K)")
    pr = c.CHAMBER_PRANDTL_FROZEN(**inp).m
    # Hot combustion gas: viscosity of order 1e-4 Pa s, gas-like Prandtl number below 1.
    assert 5e-5 < mu < 2e-4
    assert 1500 < cp < 3000
    assert 0.4 < pr < 1.0


def test_transport_does_not_disturb_frozen_performance() -> None:
    c.CHAMBER_VISCOSITY(**CHAMBER)
    fr = c.VACUUM_SPECIFIC_IMPULSE.at_exit_pressure(**{**KEROLOX, "chemistry": "frozen_throat"})
    assert fr.m_as("m/s") > 2000


def test_injector_end_pressure_exceeds_stagnation_and_tends_to_it() -> None:
    pc = CHAMBER["chamber_pressure"].m_as("bar")
    narrow = c.INJECTOR_END_PRESSURE(**CHAMBER, contraction_ratio=Q_(1.6, "")).m_as("bar")
    wide = c.INJECTOR_END_PRESSURE(**CHAMBER, contraction_ratio=Q_(20.0, "")).m_as("bar")
    # Rayleigh loss in a finite-area combustor: injector pressure above nozzle stagnation,
    # shrinking towards it as the chamber gets wider (RP-1311 FAC).
    assert narrow > wide > pc
    assert wide / pc - 1 < 0.01 < narrow / pc - 1 < 0.2


def test_injector_end_pressure_rejects_contraction_ratio_at_or_below_one() -> None:
    with pytest.raises(ValueError, match="contraction"):
        c.INJECTOR_END_PRESSURE(**CHAMBER, contraction_ratio=Q_(1.0, ""))
