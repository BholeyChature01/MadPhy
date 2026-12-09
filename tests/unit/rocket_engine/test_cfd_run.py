"""Phase 7 button path: export, run SU2 (a stand-in here), compare; stop and failures."""

from __future__ import annotations

import itertools
import sys
import threading
from pathlib import Path

import pytest
from typer.testing import CliRunner

from madphy.cfd import MESH_LEVELS, find_su2, run_cfd
from madphy.cli import app
from madphy.core.errors import MadPhyError
from madphy.core.run import run_design

ROOT = Path(__file__).resolve().parents[3]
FAKE = [sys.executable, str(ROOT / "tests" / "fixtures" / "fake_su2.py")]


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    spec = ROOT / "examples" / "methalox_5kN_bell" / "spec.json"
    return run_design(spec, tmp_path_factory.mktemp("runs")).run_dir


def test_mesh_levels_refine_by_two_from_a_coarse_default() -> None:
    names = list(MESH_LEVELS)
    assert names[0] == "coarse"
    for a, b in itertools.pairwise(names):
        assert MESH_LEVELS[b] == (2 * MESH_LEVELS[a][0], 2 * MESH_LEVELS[a][1])


def test_run_cfd_exports_runs_and_compares(run: Path) -> None:
    lines: list[str] = []
    res = run_cfd(run, level="coarse", su2_command=FAKE, log=lines.append, iterations=50)
    assert res.case_dir.parent == run / "cfd" and res.case_dir.name.endswith("-coarse")
    assert any("fake SU2 starting" in ln for ln in lines)
    assert abs(res.comparison.rows["mass_flow"]["error_pct"]) < 0.2
    assert (res.case_dir / "comparison.md").is_file()
    assert "ITER= 50" in (res.case_dir / "nozzle.cfg").read_text()


def test_solver_failure_is_reported_with_its_log(
    run: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_SU2_MODE", "fail")
    with pytest.raises(MadPhyError, match="exit code 1"):
        run_cfd(run, level="coarse", su2_command=FAKE, log=lambda s: None)


def test_stop_ends_the_solver(run: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_SU2_MODE", "hang")
    stop = threading.Event()
    threading.Timer(3.0, stop.set).start()
    with pytest.raises(MadPhyError, match="stopped"):
        run_cfd(run, level="coarse", su2_command=FAKE, log=lambda s: None, cancel=stop)


def test_unknown_level_is_refused(run: Path) -> None:
    with pytest.raises(MadPhyError, match="mesh level"):
        run_cfd(run, level="huge", su2_command=FAKE, log=lambda s: None)


def test_find_su2_explains_where_it_looked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MADPHY_SU2_CFD", raising=False)
    monkeypatch.setenv("PATH", "")
    with pytest.raises(MadPhyError, match="MADPHY_SU2_CFD"):
        find_su2(None)
    assert find_su2(sys.executable) == [sys.executable]


def test_cli_cfd_run(run: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import madphy.cfd

    monkeypatch.setattr(madphy.cfd, "find_su2", lambda explicit: FAKE)
    res = CliRunner().invoke(app, ["cfd", "run", str(run), "--iterations", "20"])
    assert res.exit_code == 0, res.output
    assert "mass_flow" in res.output
