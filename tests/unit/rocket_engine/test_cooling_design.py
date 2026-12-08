"""Cooling march end to end: conservation, refinement, spec handling and each margin check."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from madphy.core.provenance import NotComputed, Value
from madphy.core.verification import CheckStatus, run_checks
from rocket_engine.cooling import _INPUTS, _inputs
from rocket_engine.cooling.march import march
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


def _data(name: str = "methalox_5kN_bell") -> dict[str, Any]:
    return json.loads((EXAMPLES / name / "spec.json").read_text(encoding="utf-8"))


def _with_cooling(**change: Any) -> RocketEngineSpec:
    data = _data()
    data["nozzle"]["cooling"] |= change
    return RocketEngineSpec.model_validate(data)


@pytest.fixture(scope="module")
def methalox() -> Any:
    return PLUGIN.design(RocketEngineSpec.model_validate(_data()))


def _march_inputs(design: Any) -> Any:
    q = {k: design.card[k].quantity for k in _INPUTS}
    return _inputs({**q, "fuel": "CH4(L)", "material": "cucrzr_lpbf_aged"})


def test_energy_is_conserved(methalox: Any) -> None:
    r = march(_march_inputs(methalox))
    assert r.coolant_enthalpy_rise == pytest.approx(r.heat_load, rel=1e-3)
    assert r.coolant_temperature[0] > r.coolant_temperature[-1]  # heated towards the injector


def test_step_refinement_changes_peak_wall_temperature_little(methalox: Any) -> None:
    c = _march_inputs(methalox)
    coarse = march(c).hot_wall_temperature.max()
    fine = march(dataclasses.replace(c, step=c.step / 2)).hot_wall_temperature.max()
    assert fine == pytest.approx(coarse, rel=0.01)


def test_peak_heat_flux_is_at_the_throat(methalox: Any) -> None:
    r = march(_march_inputs(methalox))
    rt = methalox.card["throat_radius"].quantity.m_as("m")
    assert abs(r.x[int(np.argmax(r.heat_flux))]) < 0.1 * rt


def test_examples_design_with_cooling_and_pass(methalox: Any) -> None:
    assert isinstance(methalox.card["max_hot_wall_temperature"], Value)
    failed = {r.check_id.split(".")[-1] for r in run_checks(methalox, PLUGIN.checks()).failures()}
    # Cooling passes; only structure fails: closeout hoop stress at the exit and the
    # room-temperature-only yield (see the example).
    assert failed == {
        "jacket_stress_margin",
        "structural_allowable_temperature",
    }
    rp1 = PLUGIN.design(RocketEngineSpec.model_validate(_data("kerolox_5kN_bell")))
    assert any("n-dodecane" in a for a in rp1.assumptions)
    assert any("carbon deposits" in a for a in rp1.assumptions)
    assert not any("carbon deposits" in a for a in methalox.assumptions)


def test_spec_without_cooling_still_designs() -> None:
    data = _data()
    del data["nozzle"]["cooling"]
    d = PLUGIN.design(RocketEngineSpec.model_validate(data))
    assert isinstance(d.card["cooling"], NotComputed)
    report = run_checks(d, PLUGIN.checks())
    assert report.passed
    hot = next(r for r in report.results if r.check_id.endswith("hot_wall_temperature_margin"))
    assert hot.status == CheckStatus.NOT_APPLICABLE


def test_missing_cooling_field_is_a_clear_error() -> None:
    data = _data()
    del data["nozzle"]["cooling"]["channel_height"]
    with pytest.raises(ValidationError, match="channel_height"):
        RocketEngineSpec.model_validate(data)


@pytest.mark.parametrize(
    ("change", "failing"),
    [
        ({"hot_wall_temperature_limit": "600 K"}, "hot_wall_temperature_margin"),
        ({"coolant_wall_temperature_limit": "600 K"}, "coolant_wall_temperature_margin"),
        ({"coolant_inlet_pressure": "21 bar"}, "cooling_computed"),  # methane boils in bulk
        ({"rib_width": "5 mm"}, "channel_width_positive"),
        ({"channel_height": "2.5 mm"}, "channels_fit_wall"),
    ],
)
def test_each_cooling_error_check_trips(change: dict[str, Any], failing: str) -> None:
    d = PLUGIN.design(_with_cooling(**change))
    failed = {r.check_id.split(".")[-1] for r in run_checks(d, PLUGIN.checks()).failures()}
    assert failing in failed


def test_outlet_pressure_check_trips_on_a_high_drop() -> None:
    # Shallow channels: the pressure drop leaves the coolant below chamber pressure (but > 0).
    d = PLUGIN.design(_with_cooling(channel_height="0.65 mm"))
    report = run_checks(d, PLUGIN.checks())
    failed = {r.check_id.split(".")[-1] for r in report.failures()}
    assert "coolant_outlet_pressure" in failed, d.card.get("cooling")
