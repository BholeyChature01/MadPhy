"""Engine solids from the design card: profiles trace to card values; volumes close."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from madphy.core.errors import GeometryError
from madphy.geometry.parts import RevolvedPart
from rocket_engine.geometry import PROFILE_STEP_MM, engine_parts
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


def _spec(name: str, **nozzle: Any) -> RocketEngineSpec:
    data = json.loads((EXAMPLES / name / "spec.json").read_text(encoding="utf-8"))
    data["nozzle"] |= nozzle
    data.pop("assembly", None)  # the plain wall; the featured engine is in test_assembly.py
    return RocketEngineSpec.model_validate(data)


def _mm(card: Any, key: str) -> Any:
    return card[key].quantity.m_as("mm")


@pytest.fixture(scope="module")
def bell() -> Any:
    d = PLUGIN.design(_spec("kerolox_5kN_bell"))
    return d, engine_parts(d)


def test_bell_is_one_wall_through_chamber_throat_and_exit(bell: Any) -> None:
    d, parts = bell
    c = d.card
    (p,) = parts
    lcyl, lconv = _mm(c, "cylinder_length"), _mm(c, "convergent_length")
    assert p.x[0] == pytest.approx(-(lcyl + lconv))
    assert p.x[-1] == pytest.approx(_mm(c, "nozzle_length"))
    assert p.r_in[0] == pytest.approx(_mm(c, "chamber_radius"))
    assert np.interp(-lconv, p.x, p.r_in) == pytest.approx(_mm(c, "chamber_radius"))
    assert np.interp(0.0, p.x, p.r_in) == pytest.approx(_mm(c, "throat_radius"))
    assert p.r_in[-1] == pytest.approx(_mm(c, "exit_radius"))
    assert np.min(p.r_in) == pytest.approx(_mm(c, "throat_radius"))
    assert np.max(np.diff(p.x)) <= PROFILE_STEP_MM + 1e-9


def test_bell_wall_thickness_is_normal_on_straight_segments(bell: Any) -> None:
    d, (p,) = bell
    c = d.card
    t, alpha = _mm(c, "wall_thickness"), c["convergent_half_angle"].quantity.m_as("rad")
    lconv = _mm(c, "convergent_length")
    x_cyl, x_cone = -lconv - 0.5 * _mm(c, "cylinder_length"), -0.5 * lconv
    thick = p.r_out - p.r_in
    assert np.interp(x_cyl, p.x, thick) == pytest.approx(t)
    assert np.interp(x_cone, p.x, thick) == pytest.approx(t / math.cos(alpha), rel=1e-6)


def test_bell_gas_volume_to_the_throat_is_the_chamber_volume(bell: Any) -> None:
    d, (p,) = bell
    up = p.x <= 0.0
    gas = RevolvedPart("gas", p.x[up], np.zeros(up.sum()), p.r_in[up])
    assert gas.volume() == pytest.approx(d.card["chamber_volume"].quantity.m_as("mm^3"))


def test_inconsistent_chamber_refuses_to_build() -> None:
    chamber = {
        "characteristic_length": "1 cm",
        "contraction_ratio": 4.0,
        "convergent_half_angle": "30 deg",
    }
    d = PLUGIN.design(_spec("kerolox_5kN_bell", chamber=chamber))
    with pytest.raises(GeometryError, match="cylinder length"):
        engine_parts(d)


def test_aerospike_plug_and_cowl_ring() -> None:
    d = PLUGIN.design(_spec("kerolox_5kN_aerospike"))
    c = d.card
    plug, cowl = engine_parts(d)
    assert plug.x[0] == 0.0 and plug.r_out[-1] == 0.0 and np.all(plug.r_in == 0.0)
    assert plug.x[-1] == pytest.approx(_mm(c, "nozzle_length"))
    r_lip, x_lip = _mm(c, "exit_radius"), _mm(c, "cowl_lip_x")
    assert cowl.x[-1] == pytest.approx(x_lip)
    assert cowl.x[-1] - cowl.x[0] == pytest.approx(_mm(c, "cowl_length"))
    assert np.all(cowl.r_in == pytest.approx(r_lip))
    assert np.all(cowl.r_out - cowl.r_in == pytest.approx(_mm(c, "wall_thickness")))
    assert plug.r_out.max() < r_lip  # disjoint: two components expected


def test_cli_geometry_build_from_a_run_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    from madphy.cli import app
    from madphy.core import plugin as plugin_mod
    from madphy.geometry import build as build_mod
    from tests.unit.geometry.test_build import _fake

    monkeypatch.delenv(plugin_mod.EXTRA_PLUGINS_ENV, raising=False)
    plugin_mod.clear_plugins()
    calls: list[str] = []
    monkeypatch.setattr(build_mod, "_run_backend", _fake(True, calls))
    runner = CliRunner()
    # Geometry is built only for designs whose checks pass; the example's structure section
    # fails honestly (room-temperature yield), so build from a copy without it.
    data = json.loads((EXAMPLES / "kerolox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    del data["nozzle"]["cooling"]["structure"]
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(data), encoding="utf-8")
    runs = tmp_path / "runs"
    assert runner.invoke(app, ["design", str(spec), "--runs-dir", str(runs)]).exit_code == 0
    (run_dir,) = [p for p in runs.iterdir() if p.is_dir()]
    res = runner.invoke(app, ["geometry", "build", str(run_dir), "--kernel", "cadquery"])
    assert res.exit_code == 0, res.output
    assert calls == ["cadquery"] and "parts: thrust_chamber" in res.output
    (out,) = (run_dir / "geometry").iterdir()
    summary = json.loads((out / "geometry.json").read_text(encoding="utf-8"))
    assert "not structurally checked" in summary["label"]
    assert summary["mesh_check"]["components_expected"] == 1
    # the design run itself is untouched by the geometry subfolder
    assert runner.invoke(app, ["verify", str(run_dir)]).exit_code == 0
    # a tampered design card is refused
    card = run_dir / "design_card.json"
    card.write_text(card.read_text(encoding="utf-8") + " ", encoding="utf-8")
    res = runner.invoke(app, ["geometry", "build", str(run_dir)])
    assert res.exit_code != 0 and "does not reproduce" in res.output
    plugin_mod.clear_plugins()


def test_failing_design_builds_only_on_request_and_is_stamped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    from madphy.cli import EXIT_CHECKS_FAILED, EXIT_INPUT_ERROR, app
    from madphy.core import plugin as plugin_mod
    from madphy.geometry import build as build_mod
    from tests.fixtures.failing_bell import failing_bell_spec
    from tests.unit.geometry.test_build import _fake

    monkeypatch.delenv(plugin_mod.EXTRA_PLUGINS_ENV, raising=False)
    plugin_mod.clear_plugins()
    monkeypatch.setattr(build_mod, "_run_backend", _fake(True, []))
    runner = CliRunner()
    runs = tmp_path / "runs"
    spec = failing_bell_spec(tmp_path)  # fails structural_allowable_temperature
    assert runner.invoke(app, ["design", str(spec), "--runs-dir", str(runs)]).exit_code == 1
    (run_dir,) = [p for p in runs.iterdir() if p.is_dir()]
    cmd = ["geometry", "build", str(run_dir), "--kernel", "cadquery"]
    res = runner.invoke(app, cmd)
    assert res.exit_code == EXIT_INPUT_ERROR and "design checks failed" in res.output
    assert not (run_dir / "geometry").exists()
    res = runner.invoke(app, [*cmd, "--allow-failed-checks"])
    assert res.exit_code == EXIT_CHECKS_FAILED, res.output  # built, but the design still fails
    assert "NOT FOR MANUFACTURE" in res.output
    (out,) = (run_dir / "geometry").iterdir()
    assert out.name.endswith("-CHECKS-FAILED")
    label = json.loads((out / "geometry.json").read_text(encoding="utf-8"))["label"]
    assert label.startswith("CHECKS FAILED") and "structural_allowable_temperature" in label
    note = (out / "NOT_FOR_MANUFACTURE.txt").read_text(encoding="utf-8")
    assert "structural_allowable_temperature" in note
    plugin_mod.clear_plugins()
