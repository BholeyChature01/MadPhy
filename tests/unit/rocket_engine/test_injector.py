"""O-F-O triplet injector sizing models (SP-125 eqs. 4-39 to 4-44)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from madphy.core.provenance import NotComputed
from madphy.core.units import Q_
from madphy.core.verification import CheckStatus, run_checks
from rocket_engine import injector as inj
from rocket_engine.cooling.coolant import coolant_for
from rocket_engine.injector import INJECTOR_FAILED
from rocket_engine.injector.orifice import orifice_mass_flux
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"

LOX = {
    "mass_flow": Q_(1.2, "kg/s"),
    "supply_temperature": Q_(90.17, "K"),
    "supply_pressure": Q_(25.0, "bar"),
    "manifold_pressure": Q_(25.0, "bar"),
    "injector_end_pressure": Q_(20.5, "bar"),
    "discharge_coefficient": Q_(0.75, ""),
    "propellant": "O2(L)",
}


def test_area_is_mass_flow_over_orifice_flux() -> None:
    h = coolant_for("O2(L)").enthalpy(90.17, 25e5)
    flow = orifice_mass_flux("Oxygen", 25e5, h, 20.5e5, 0.75)
    area = inj.injection_area(**LOX).m_as("m**2")
    assert area == pytest.approx(1.2 / flow.mass_flux, rel=1e-12)
    assert inj.injection_velocity(**LOX).m_as("m/s") == pytest.approx(flow.velocity, rel=1e-12)
    assert inj.injector_choked(**LOX).m == 0.0


def test_supply_state_is_throttled_at_constant_enthalpy() -> None:
    # Hot methane from the jacket at 50 bar, throttled to a 24 bar manifold (calibration
    # orifice): the manifold enthalpy is the supply enthalpy, not h(T_supply, p_manifold).
    hot = {
        **LOX,
        "propellant": "CH4(L)",
        "mass_flow": Q_(0.4, "kg/s"),
        "supply_temperature": Q_(650.0, "K"),
        "supply_pressure": Q_(50.0, "bar"),
        "manifold_pressure": Q_(24.0, "bar"),
    }
    h = coolant_for("CH4(L)").enthalpy(650.0, 50e5)
    flow = orifice_mass_flux("Methane", 24e5, h, 20.5e5, 0.75)
    assert inj.injection_area(**hot).m_as("m**2") == pytest.approx(0.4 / flow.mass_flux)


def test_manifold_pressure_is_eq_4_44() -> None:
    pm = inj.manifold_pressure(injector_end_pressure=Q_(20.5, "bar"), pressure_drop=Q_(4, "bar"))
    assert pm.m_as("bar") == pytest.approx(24.5)


def test_hole_diameter_fills_the_total_area() -> None:
    d = inj.hole_diameter(injection_area=Q_(100.0, "mm**2"), hole_count=Q_(20, "")).m_as("mm")
    assert 20 * math.pi * d**2 / 4 == pytest.approx(100.0)


def test_triplet_has_two_oxidizer_holes_per_element() -> None:
    assert inj.triplet_oxidizer_hole_count(element_count=Q_(37, "")).m == 74


def test_momentum_ratio_is_eq_4_42() -> None:
    # SP-125 Sample Calc 4-8 (A-1): (121 ft/s x 1941 lb/s) / (144 ft/s x 827 lb/s) = 1.97.
    rm = inj.momentum_ratio(
        oxidizer_mass_flow=Q_(1941, "lb/s"),
        oxidizer_injection_velocity=Q_(121, "ft/s"),
        fuel_mass_flow=Q_(827, "lb/s"),
        fuel_injection_velocity=Q_(144, "ft/s"),
    )
    assert rm.m == pytest.approx(1.97, abs=0.005)


# --- end to end: the methalox example with an injector section -------------------------------

INJ = {
    "type": "triplet_ofo",
    "element_count": 12,
    "fuel_pressure_drop": "4 bar",
    "oxidizer_pressure_drop": "4 bar",
    "fuel_discharge_coefficient": 0.75,
    "oxidizer_discharge_coefficient": 0.75,
}


def _design(change: dict[str, Any] | None = None, **top: Any) -> Any:
    data = json.loads((EXAMPLES / "methalox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    data["injector"] = {**INJ, **(change or {})}
    del data["nozzle"]["cooling"]["structure"]  # its honest failure is tested elsewhere
    data |= top
    return PLUGIN.design(RocketEngineSpec.model_validate(data))


def _status(d: Any) -> dict[str, CheckStatus]:
    return {r.check_id.split(".")[-1]: r.status for r in run_checks(d, PLUGIN.checks()).results}


def test_example_with_injector_sizes_and_passes() -> None:
    d = _design()
    st = _status(d)
    assert run_checks(d, PLUGIN.checks()).passed
    for k in ("injector_computed", "fuel_injection_pressure_available"):
        assert st[k] == CheckStatus.PASS
    pi, pc = (d.card[k].quantity.m_as("bar") for k in ("injector_end_pressure", "chamber_pressure"))
    assert pi > pc
    assert d.card["fuel_manifold_pressure"].quantity.m_as("bar") == pytest.approx(pi + 4)
    # Hot gaseous methane from the jacket: a much faster jet than the liquid oxygen.
    v = {s: d.card[f"{s}_injection_velocity"].quantity.m_as("m/s") for s in ("fuel", "oxidizer")}
    assert v["fuel"] > 5 * v["oxidizer"]


def test_spec_without_injector_reports_not_computed() -> None:
    data = json.loads((EXAMPLES / "methalox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    del data["injector"], data["feed"], data["assembly"]
    d = PLUGIN.design(RocketEngineSpec.model_validate(data))
    assert isinstance(d.card["injector"], NotComputed)
    assert _status(d)["injector_computed"] == CheckStatus.NOT_APPLICABLE


@pytest.mark.parametrize(
    ("change", "check", "status"),
    [
        ({"fuel_discharge_coefficient": 0.95}, "injector_discharge_coefficient_range", "warn"),
        ({"oxidizer_pressure_drop": "2 bar"}, "injector_pressure_drop_fraction", "warn"),
        ({"fuel_pressure_drop": "30 bar"}, "injector_choked", "warn"),  # p_c/p_m ~ 0.4
        ({"fuel_pressure_drop": "35 bar"}, "fuel_injection_pressure_available", "fail"),
    ],
)
def test_each_injector_check_trips(change: dict[str, Any], check: str, status: str) -> None:
    assert _status(_design(change))[check] == CheckStatus(status)


def test_unsupported_oxidizer_fails_sizing_loudly() -> None:
    # Gaseous O2 has no injector fluid model yet: the sizing fails, it is not skipped.
    d = _design(propellants={
        "fuel": {"name": "CH4(L)", "temperature": "111.64 K"},
        "oxidizer": {"name": "O2", "temperature": "300 K"},
    })  # fmt: skip
    entry = d.card["injector"]
    assert isinstance(entry, NotComputed) and entry.reason.startswith(INJECTOR_FAILED)
    assert _status(d)["injector_computed"] == CheckStatus.FAIL


def test_missing_injector_field_is_a_clear_error() -> None:
    data = json.loads((EXAMPLES / "methalox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    data["injector"] = {k: v for k, v in INJ.items() if k != "element_count"}
    with pytest.raises(ValidationError, match="element_count"):
        RocketEngineSpec.model_validate(data)
