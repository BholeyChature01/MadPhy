"""CoolProp coolant wrapper: fluid mapping, known reference points, stand-in labelling."""

from __future__ import annotations

import pytest

from madphy.core.errors import MadPhyError
from rocket_engine.cooling.coolant import coolant_for


def test_methane_normal_boiling_point() -> None:
    # Setzmann & Wagner methane EOS (used by CoolProp): T_sat(1 atm) = 111.67 K.
    ch4 = coolant_for("CH4(L)")
    assert ch4.stand_in is None
    assert ch4.saturation_temperature(101325.0) == pytest.approx(111.67, abs=0.01)
    assert ch4.saturation_temperature(2 * ch4.critical_pressure) is None


def test_state_round_trips_through_enthalpy() -> None:
    ch4 = coolant_for("CH4(L)")
    h = ch4.enthalpy(120.0, 50e5)
    s = ch4.state(50e5, h)
    assert s.temperature == pytest.approx(120.0, abs=1e-6)
    assert s.density > 300  # compressed liquid
    assert s.prandtl == pytest.approx(s.viscosity * s.cp / s.conductivity)


def test_rp1_is_a_labelled_stand_in_with_quantified_error() -> None:
    rp1 = coolant_for("RP-1")
    assert rp1.fluid == "n-Dodecane"
    assert rp1.stand_in is not None
    assert "n-dodecane" in rp1.stand_in and "Huber" in rp1.stand_in
    assert "%" in rp1.stand_in


def test_unsupported_coolant_fails_loudly() -> None:
    with pytest.raises(MadPhyError, match="no coolant model"):
        coolant_for("H2(L)")


def test_lox_maps_to_coolprop_oxygen_without_stand_in() -> None:
    lox = coolant_for("O2(L)")
    assert (lox.fluid, lox.stand_in) == ("Oxygen", None)
