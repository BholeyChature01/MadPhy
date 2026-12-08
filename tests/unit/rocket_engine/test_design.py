"""rocket_engine spec, design() and checks, end to end through the CLI."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from typer.testing import CliRunner

from madphy.cli import app
from madphy.core import plugin as plugin_mod
from madphy.core.errors import SpecError
from madphy.core.provenance import NotComputed
from madphy.core.spec import load_spec
from madphy.core.verification import run_checks
from rocket_engine.gasdyn.isentropic import _nu
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "kerolox_5kN_bell" / "spec.json"
MODELS = {"rocket_engine": RocketEngineSpec}


def _data() -> dict[str, Any]:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


_CH = {"characteristic_length": "1 m", "contraction_ratio": 4.0, "convergent_half_angle": "30 deg"}


def _write(tmp_path: Path, data: dict[str, Any]) -> Path:
    p = tmp_path / "spec.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


@pytest.mark.parametrize(
    "change",
    [
        {"expansion": {}},
        {"expansion": {"exit_pressure": "1 atm", "area_ratio": 4.0}},
        {"expansion": {"area_ratio": 0.5}},
        {"mixture_ratio": 0},
        {"chamber_pressure": "-20 bar"},
        {"thrust": "5 kg"},
        {"nozzle": {"type": "aerospike"}},
        {"nozzle": {**_data()["nozzle"], "contour": "rao"}},
        {"nozzle": {"type": "annular_aerospike", "contour": "angelino"}},
        {"nozzle": {"type": "bell", "contour": "ideal_minimum_length"}},  # no chamber, wall
        {"nozzle": {**_data()["nozzle"], "wall_thickness": "0 mm"}},
        {"nozzle": {**_data()["nozzle"], "chamber": {**_CH, "contraction_ratio": 1.0}}},
        {"nozzle": {**_data()["nozzle"], "chamber": {**_CH, "convergent_half_angle": "90 deg"}}},
        {"nozzle": {**_data()["nozzle"], "chamber": {**_CH, "characteristic_length": "1"}}},
        {"nozzle": {"type": "annular_aerospike", "wall_thickness": "2 mm"}},  # no cowl_length
        {"nozzle_type": "bell"},
        {"chemistry": "magic"},
        {"burn_time": "10 s"},
    ],
)
def test_invalid_specs_rejected(tmp_path: Path, change: dict[str, Any]) -> None:
    with pytest.raises(SpecError):
        load_spec(_write(tmp_path, {**_data(), **change}), spec_models=MODELS)


def test_schema_1_is_rejected_with_migration_hint(tmp_path: Path) -> None:
    data = {**_data(), "schema_version": "1", "nozzle_type": "bell"}
    del data["nozzle"]
    with pytest.raises(SpecError, match=re.escape('"nozzle" section')):
        load_spec(_write(tmp_path, data), spec_models=MODELS)


def test_schema_2_is_rejected_with_migration_hint(tmp_path: Path) -> None:
    data = {**_data(), "schema_version": "2", "nozzle": {"type": "bell"}}
    with pytest.raises(SpecError, match=re.escape('"chamber" {characteristic_length')):
        load_spec(_write(tmp_path, data), spec_models=MODELS)


def _design(spec: RocketEngineSpec) -> Any:
    d = PLUGIN.design(spec)
    return d, {k: v.quantity for k, v in d.card.items() if hasattr(v, "quantity")}


# Liner passes on rib-span bending; the 0.4 mm kerolox closeout (2 - 1 - 0.6 mm) cannot hold the
# chamber hoop force p_g r + p_co h, and the cited yield is room-temperature only.
STRUCTURE_FAILS = [
    "jacket_stress_margin",
    "structural_allowable_temperature",
]


def test_example_design_card_is_consistent() -> None:
    spec = load_spec(EXAMPLE, spec_models=MODELS)
    assert isinstance(spec, RocketEngineSpec)
    d, c = _design(spec)
    thrust = c["thrust_coefficient"] * c["chamber_pressure"] * c["throat_area"]
    assert thrust.m_as("kN") == pytest.approx(5.0, rel=1e-9)
    assert (c["fuel_mass_flow"] + c["oxidizer_mass_flow"]).m_as("kg/s") == pytest.approx(
        c["mass_flow"].m_as("kg/s")
    )
    assert c["specific_impulse"].m_as("m/s") == pytest.approx((thrust / c["mass_flow"]).m_as("m/s"))
    assert c["exit_mach"].m > 1
    # pe = pa (1 atm): CF at ambient equals CEA's optimum-expansion value u_e/c*
    assert c["thrust_coefficient"].m < c["thrust_coefficient_max"].m
    # bell contour: starts at the throat radius, ends at the sized exit area
    x, r = c["nozzle_contour_x"].m_as("m"), c["nozzle_contour_r"].m_as("m")
    assert x[0] == 0.0 and r[0] == pytest.approx(c["throat_radius"].m_as("m"))
    assert x[-1] == pytest.approx(c["nozzle_length"].m_as("m"))
    assert (math.pi * c["exit_radius"] ** 2).m_as("m^2") == pytest.approx(
        c["exit_area"].m_as("m^2"), rel=5e-3
    )
    assert 0 < c["throat_wall_angle"].m_as("degree") < 90
    # chamber: V_c = L* A_t, and cylinder + frustum volumes add back to V_c
    rc, rt, lconv = c["chamber_radius"], c["throat_radius"], c["convergent_length"]
    assert (rc**2 / rt**2).m_as("") == pytest.approx(c["contraction_ratio"].m)
    v = math.pi * (rc**2 * c["cylinder_length"] + lconv * (rc**2 + rc * rt + rt**2) / 3)
    assert v.m_as("m^3") == pytest.approx(c["chamber_volume"].m_as("m^3"))
    assert c["chamber_volume"].m_as("m^3") == pytest.approx(
        (c["characteristic_length"] * c["throat_area"]).m_as("m^3")
    )
    assert c["cylinder_length"].m > 0
    # C_F curve: vacuum end = Ivac/c*, and it passes through the design point (pa = 1 atm)
    pa, cf = c["ambient_pressure_grid"].m_as("atm"), c["thrust_coefficient_curve"].m
    assert pa[0] == 0.0 and cf[0] == pytest.approx(
        (c["vacuum_specific_impulse"] / c["characteristic_velocity"]).m_as("")
    )
    assert np.interp(1.0, pa, cf) == pytest.approx(c["thrust_coefficient"].m, rel=1e-9)
    report = run_checks(d, PLUGIN.checks())
    # Only the structure checks fail: the example's yield strength is NASA's room-temperature
    # value (no cited allowable at the ~900 K liner temperature), so failing is the honest result.
    assert sorted(r.check_id.split(".")[-1] for r in report.failures()) == STRUCTURE_FAILS
    # Viscous RP-1 stand-in near the channel inlet is below Dittus-Boelter's Re range: flagged.
    warned = [r.check_id for r in report.warnings()]
    assert warned == ["rocket_engine.cooling_correlation_validity"]


def test_inconsistent_chamber_inputs_fail_the_cylinder_check() -> None:
    nozzle = {**_data()["nozzle"], "chamber": {**_CH, "characteristic_length": "1 cm"}}
    spec = RocketEngineSpec.model_validate({**_data(), "nozzle": nozzle})
    d, c = _design(spec)
    assert c["cylinder_length"].m < 0
    report = run_checks(d, PLUGIN.checks())
    assert [r.check_id for r in report.failures()] == ["rocket_engine.chamber_cylinder_positive"]


def test_area_ratio_mode_matches_exit_pressure_mode() -> None:
    spec = load_spec(EXAMPLE, spec_models=MODELS)
    assert isinstance(spec, RocketEngineSpec)
    _, by_pe = _design(spec)
    data = {**_data(), "expansion": {"area_ratio": by_pe["area_ratio"].m}}
    spec2 = RocketEngineSpec.model_validate(data)
    _, by_eps = _design(spec2)
    assert by_eps["exit_pressure"].m_as("atm") == pytest.approx(1.0, rel=1e-4)
    assert by_eps["specific_impulse"].m_as("m/s") == pytest.approx(
        by_pe["specific_impulse"].m_as("m/s"), rel=1e-5
    )


def test_cli_design_and_verify(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(plugin_mod.EXTRA_PLUGINS_ENV, raising=False)
    plugin_mod.clear_plugins()  # discover through the installed entry point
    runner = CliRunner()
    res = runner.invoke(app, ["design", str(EXAMPLE), "--runs-dir", str(tmp_path)])
    assert res.exit_code == 1, res.output  # structure checks fail (see STRUCTURE_FAILS)
    (run_dir,) = [p for p in tmp_path.iterdir() if p.is_dir()]
    report = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "specific_impulse" in report and "validated" not in report.lower()
    res = runner.invoke(app, ["verify", str(run_dir)])
    # Reproducible, but verify still reports the stored failing checks (exit 1, not 3).
    assert res.exit_code == 1 and "reproducible" in res.output, res.output
    plugin_mod.clear_plugins()


AEROSPIKE = EXAMPLE.parents[1] / "kerolox_5kN_aerospike" / "spec.json"


def test_aerospike_example_same_engine_other_nozzle() -> None:
    bell = load_spec(EXAMPLE, spec_models=MODELS)
    spike = load_spec(AEROSPIKE, spec_models=MODELS)
    assert isinstance(bell, RocketEngineSpec) and isinstance(spike, RocketEngineSpec)
    d, c = _design(spike)
    _, b = _design(bell)
    # same engine sizing: the nozzle type only changes the contour
    assert c["throat_area"].m_as("m^2") == pytest.approx(b["throat_area"].m_as("m^2"))
    # plug: starts below the lip, ends on the axis; lip circle is the exit area
    r = c["nozzle_contour_r"].m_as("m")
    assert 0 < r[0] < c["exit_radius"].m_as("m") and r[-1] == 0.0
    assert (math.pi * c["exit_radius"] ** 2).m_as("m^2") == pytest.approx(
        c["exit_area"].m_as("m^2")
    )
    # SP-8120 p. 21: throat flow inclined at nu(Me) toward the axis
    assert c["throat_wall_angle"].m_as("degree") == pytest.approx(
        math.degrees(_nu(c["contour_exit_mach"].m, c["throat_gamma"].m))
    )
    assert isinstance(d.card["thrust_coefficient_curve"], NotComputed)
    # lip downstream of the throat point B by L sin(nu_e) (straight sonic line)
    assert c["cowl_lip_x"].m > 0
    report = run_checks(d, PLUGIN.checks())
    assert report.passed, [r.message for r in report.failures()]
    assert not report.warnings()


def test_cli_design_aerospike(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(plugin_mod.EXTRA_PLUGINS_ENV, raising=False)
    plugin_mod.clear_plugins()
    runner = CliRunner()
    res = runner.invoke(app, ["design", str(AEROSPIKE), "--runs-dir", str(tmp_path)])
    assert res.exit_code == 0, res.output
    (run_dir,) = [p for p in tmp_path.iterdir() if p.is_dir()]
    assert runner.invoke(app, ["verify", str(run_dir)]).exit_code == 0
    plugin_mod.clear_plugins()
