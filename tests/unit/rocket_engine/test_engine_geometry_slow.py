"""Real CadQuery builds of both example engines (slow, opt-in): uv run pytest -m slow."""

from __future__ import annotations

from pathlib import Path

import pytest

from madphy.core.run import run_design
from madphy.geometry.build import build_run_geometry
from madphy.geometry.project import GeometrySettings

pytestmark = pytest.mark.slow
EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


@pytest.mark.parametrize(
    ("example", "genus"), [("kerolox_5kN_bell", [1]), ("kerolox_5kN_aerospike", [0, 1])]
)
def test_cadquery_engine_solid(tmp_path: Path, example: str, genus: list[int]) -> None:
    pytest.importorskip("cadquery")
    run = run_design(EXAMPLES / example / "spec.json", tmp_path)
    settings = GeometrySettings(kernel="cadquery", fallback_to_cadquery=False)
    res = build_run_geometry(run.run_dir, settings, log=lambda _: None)
    mc = res.summary["mesh_check"]
    assert res.ok, res.summary["attempts"]
    # zero-area triangles at the plug tip are dropped first (ADR-0003 finding 3)
    assert mc["watertight"] and mc["components_ok"] and sorted(mc["genus"]) == genus
    assert abs(mc["volume_error_pct"]) < 0.5
    assert res.summary["attempts"][-1]["metrics"]["is_valid"]
    assert Path(res.summary["step"]).is_file()
