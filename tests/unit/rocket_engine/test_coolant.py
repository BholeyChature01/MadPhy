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
        coolant_for("N2H4")


def test_lox_maps_to_coolprop_oxygen_without_stand_in() -> None:
    lox = coolant_for("O2(L)")
    assert (lox.fluid, lox.stand_in) == ("Oxygen", None)


def test_hydrogen_coolant_supercritical_state() -> None:
    h2 = coolant_for("H2(L)")
    assert h2.fluid == "ParaHydrogen"
    assert h2.stand_in is not None and "para-hydrogen assumed" in h2.stand_in
    s = h2.state(5.0e6, h2.enthalpy(40.0, 5.0e6))
    assert s.temperature == pytest.approx(40.0, abs=1e-6) and s.density > 0
    assert h2.saturation_temperature(5.0e6) is None  # above p_crit (about 1.29 MPa)


def test_hydrogen_subcritical_inlet_reports_saturation() -> None:
    # Leachman et al. (2009) para-hydrogen EOS via CoolProp: normal boiling point 20.27 K.
    assert coolant_for("H2(L)").saturation_temperature(101325.0) == pytest.approx(20.27, abs=0.01)


def test_unknown_coolant_lists_hydrogen() -> None:
    with pytest.raises(MadPhyError, match=r"H2\(L\)"):
        coolant_for("N2H4")
