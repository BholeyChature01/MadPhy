"""Phase 7: SU2 case export for a bell design and comparison with SU2's outlet surface file."""

from __future__ import annotations

import copy
import csv
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from madphy.core.errors import MadPhyError
from madphy.export.su2 import read_csv_columns
from rocket_engine.cfd import compare_case, export_case
from rocket_engine.geometry.layout import bell_wall
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


def _spec(name: str, ratio: float | None) -> Any:
    data = json.loads((EXAMPLES / name / "spec.json").read_text(encoding="utf-8"))
    data = copy.deepcopy(data)
    data.pop("assembly", None)
    noz = data["nozzle"]
    noz.pop("cooling", None)
    noz.pop("throat_curvature_ratio", None)
    if ratio is not None:
        noz["throat_curvature_ratio"] = ratio
    return RocketEngineSpec.model_validate(data)


@pytest.fixture(scope="module")
def rounded() -> Any:
    return PLUGIN.design(_spec("kerolox_5kN_bell", 1.5))


@pytest.fixture(scope="module")
def case(rounded: Any, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return export_case(rounded, tmp_path_factory.mktemp("cfd") / "case", n_axial=120, n_radial=20)


def _cfg(case: Path) -> dict[str, str]:
    lines = (case / "nozzle.cfg").read_text(encoding="ascii").splitlines()
    return dict(ln.split("= ", 1) for ln in lines if "= " in ln and not ln.startswith("%"))


def _card(d: Any, key: str, unit: str) -> float:
    return float(d.card[key].quantity.m_as(unit))


def test_export_writes_the_case(case: Path) -> None:
    for name in ("nozzle.su2", "nozzle.cfg", "predictions.json", "README.md"):
        assert (case / name).is_file(), name


def test_config_takes_the_gas_and_conditions_from_the_card(case: Path, rounded: Any) -> None:
    cfg = _cfg(case)
    assert cfg["SOLVER"] == "EULER" and cfg["AXISYMMETRIC"] == "YES"
    assert cfg["FLUID_MODEL"] == "IDEAL_GAS"
    assert float(cfg["GAMMA_VALUE"]) == pytest.approx(_card(rounded, "throat_gamma", ""))
    r = 8.314462618 / _card(rounded, "chamber_molar_mass", "kg/mol")
    assert float(cfg["GAS_CONSTANT"]) == pytest.approx(r, rel=1e-6)
    inlet = [s.strip() for s in cfg["MARKER_INLET"].strip("( )").split(",")]
    assert inlet[0] == "inlet"
    assert float(inlet[1]) == pytest.approx(_card(rounded, "chamber_temperature", "K"))
    assert float(inlet[2]) == pytest.approx(_card(rounded, "chamber_pressure", "Pa"))
    outlet = [s.strip() for s in cfg["MARKER_OUTLET"].strip("( )").split(",")]
    assert float(outlet[1]) == pytest.approx(_card(rounded, "ambient_pressure", "Pa"))
    assert cfg["MARKER_SYM"] == "( axis )" and cfg["MARKER_EULER"] == "( wall )"
    assert cfg["MESH_FILENAME"] == "nozzle.su2"


def test_mesh_wall_follows_the_design_wall_in_metres(case: Path, rounded: Any) -> None:
    lines = (case / "nozzle.su2").read_text(encoding="ascii").splitlines()
    i = next(k for k, ln in enumerate(lines) if ln.startswith("NPOIN="))
    n = int(lines[i].split("= ")[1])
    pts = np.array([[float(v) for v in ln.split()[:2]] for ln in lines[i + 1 : i + 1 + n]])
    xw, rw, _ = bell_wall(rounded)
    top = pts[pts[:, 1] > 0]
    wall_r = np.array([top[top[:, 0] == x][:, 1].max() for x in np.unique(top[:, 0])])
    assert np.allclose(wall_r, np.interp(np.unique(top[:, 0]), xw / 1e3, rw / 1e3), rtol=1e-9)
    assert pts[:, 0].min() == pytest.approx(xw[0] / 1e3) and pts[:, 0].max() == pytest.approx(
        xw[-1] / 1e3
    )
    rt = _card(rounded, "throat_radius", "m")
    assert np.any(np.isclose(pts[:, 0], 0.0, atol=1e-12) & np.isclose(pts[:, 1], rt, rtol=1e-9))


def _write_surface(
    path: Path,
    y: np.ndarray,
    rho: np.ndarray,
    u: np.ndarray,
    p: np.ndarray,
    x: float,
    v: np.ndarray | None = None,
) -> None:
    v = np.zeros_like(y) if v is None else v
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            ["PointID", "x", "y", "Density", "Momentum_x", "Momentum_y", "Energy", "Pressure"]
        )
        for k in range(len(y)):
            w.writerow([k, x, y[k], rho[k], rho[k] * u[k], rho[k] * v[k], 0.0, p[k]])


def _uniform_exit(case: Path, scale_rho: float = 1.0) -> tuple[np.ndarray, ...]:
    pr = json.loads((case / "predictions.json").read_text(encoding="utf-8"))
    g, gas = pr["gas"], pr["predicted"]
    gam, rgas, p0, t0 = g["gamma"], g["gas_constant"], g["total_pressure"], g["total_temperature"]
    me = gas["exit_mach"]
    te = t0 / (1 + 0.5 * (gam - 1) * me * me)
    pe = p0 * (te / t0) ** (gam / (gam - 1))
    ue = me * math.sqrt(gam * rgas * te)
    y = np.linspace(0.0, pr["geometry"]["exit_radius"], 41)
    one = np.ones_like(y)
    return y, scale_rho * pe / (rgas * te) * one, ue * one, pe * one, pr["geometry"]["exit_x"]


def test_uniform_exit_at_the_predicted_state_reproduces_the_predictions(
    case: Path, tmp_path: Path
) -> None:
    y, rho, u, p, x = _uniform_exit(case)
    _write_surface(tmp_path / "s.csv", y, rho, u, p, x)
    res = compare_case(case, tmp_path / "s.csv")
    for q in ("mass_flow", "thrust", "exit_mach"):
        assert abs(res.rows[q]["error_pct"]) < 0.2, (q, res.rows[q])
    assert res.rows["exit_flow_angle_max"]["cfd"] == pytest.approx(0.0, abs=1e-12)
    assert res.passed is None  # no tolerance stated: reported only


def test_mass_flux_deficit_is_reported_and_judged_against_the_stated_tolerance(
    case: Path, tmp_path: Path
) -> None:
    y, rho, u, p, x = _uniform_exit(case, scale_rho=0.98)
    _write_surface(tmp_path / "s.csv", y, rho, u, p, x)
    res = compare_case(case, tmp_path / "s.csv", tolerance_pct=1.0)
    assert res.rows["mass_flow"]["error_pct"] == pytest.approx(-2.0, abs=0.25)
    assert res.passed is False
    assert compare_case(case, tmp_path / "s.csv", tolerance_pct=5.0).passed is True
    assert (case / "comparison.json").is_file() and (case / "comparison.md").is_file()


def test_points_off_the_exit_plane_fail_loudly(case: Path, tmp_path: Path) -> None:
    y, rho, u, p, x = _uniform_exit(case)
    _write_surface(tmp_path / "s.csv", y, rho, u, p, x * 0.5)
    with pytest.raises(MadPhyError, match="exit plane"):
        compare_case(case, tmp_path / "s.csv")


def test_corner_bell_uses_the_one_dimensional_sonic_flow(tmp_path: Path) -> None:
    d = PLUGIN.design(_spec("kerolox_5kN_bell", None))
    pr = json.loads(
        (export_case(d, tmp_path / "c", n_axial=60, n_radial=8) / "predictions.json").read_text()
    )
    assert pr["predicted"]["start_line_mass_ratio"] == 1.0


def test_aerospike_is_refused(tmp_path: Path) -> None:
    data = json.loads((EXAMPLES / "kerolox_5kN_aerospike" / "spec.json").read_text())
    d = PLUGIN.design(RocketEngineSpec.model_validate(data))
    with pytest.raises(MadPhyError, match="bell"):
        export_case(d, tmp_path / "a")


def test_surface_reader_matches_su2_headers(tmp_path: Path) -> None:
    y = np.linspace(0, 1, 3)
    _write_surface(tmp_path / "s.csv", y, y + 1, y, y, 0.0)
    assert set(read_csv_columns(tmp_path / "s.csv", ["Density", "Momentum_x"])) == {
        "Density",
        "Momentum_x",
    }


def test_cli_export_then_compare(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from madphy.cli import EXIT_CHECKS_FAILED, app

    runner = CliRunner()
    spec = EXAMPLES / "methalox_5kN_bell" / "spec.json"
    res = runner.invoke(app, ["design", str(spec), "--runs-dir", str(tmp_path / "runs")])
    assert res.exit_code == 0, res.output
    run = next((tmp_path / "runs").iterdir())
    out = tmp_path / "case"
    res = runner.invoke(
        app, ["cfd", "export", str(run), "--out", str(out), "--axial", "40", "--radial", "6"]
    )
    assert res.exit_code == 0, res.output
    assert json.loads((out / "predictions.json").read_text())["source_run"] == run.name
    y, rho, u, p, x = _uniform_exit(out, scale_rho=0.9)
    _write_surface(tmp_path / "s.csv", y, rho, u, p, x)
    res = runner.invoke(app, ["cfd", "compare", str(out), str(tmp_path / "s.csv")])
    assert res.exit_code == 0 and "mass_flow" in res.output, res.output
    res = runner.invoke(
        app, ["cfd", "compare", str(out), str(tmp_path / "s.csv"), "--tolerance", "2"]
    )
    assert res.exit_code == EXIT_CHECKS_FAILED and "FAIL" in res.output, res.output


def test_cli_compare_refuses_a_folder_that_is_not_a_case(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from madphy.cli import EXIT_INPUT_ERROR, app

    res = CliRunner().invoke(app, ["cfd", "compare", str(tmp_path), str(tmp_path / "s.csv")])
    assert res.exit_code == EXIT_INPUT_ERROR and "predictions.json" in res.output
