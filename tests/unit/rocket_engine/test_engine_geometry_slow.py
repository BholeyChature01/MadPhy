"""Real CadQuery builds of both example engines (slow, opt-in): uv run pytest -m slow."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from madphy.core.run import run_design
from madphy.geometry.build import build_run_geometry
from madphy.geometry.project import GeometrySettings

pytestmark = pytest.mark.slow
EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


@pytest.mark.parametrize(
    ("example", "genus", "truncation"),
    [
        ("kerolox_5kN_bell", [1], None),
        ("kerolox_5kN_aerospike", [0, 1], None),
        ("kerolox_5kN_aerospike", [0, 1], 0.2),  # flat-base truncated plug
    ],
)
def test_cadquery_engine_solid(
    tmp_path: Path, example: str, genus: list[int], truncation: float | None
) -> None:
    pytest.importorskip("cadquery")
    data = json.loads((EXAMPLES / example / "spec.json").read_text(encoding="utf-8"))
    if truncation is not None:
        data["nozzle"]["truncation_fraction"] = truncation
    # Geometry is built only for passing designs; drop the honestly failing structure section.
    data["nozzle"].get("cooling", {}).pop("structure", None)
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(data), encoding="utf-8")
    run = run_design(spec, tmp_path / "runs")
    settings = GeometrySettings(kernel="cadquery", fallback_to_cadquery=False)
    res = build_run_geometry(run.run_dir, settings, log=lambda _: None)
    mc = res.summary["mesh_check"]
    assert res.ok, res.summary["attempts"]
    # zero-area triangles at the plug tip are dropped first (ADR-0003 finding 3)
    assert mc["watertight"] and mc["components_ok"] and sorted(mc["genus"]) == genus
    assert abs(mc["volume_error_pct"]) < 0.5
    assert res.summary["attempts"][-1]["metrics"]["is_valid"]
    assert Path(res.summary["step"]).is_file()
