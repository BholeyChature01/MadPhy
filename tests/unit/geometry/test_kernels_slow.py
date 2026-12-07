"""Real kernel builds (slow, opt-in): uv run pytest -m slow."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from madphy.geometry.build import build_geometry
from madphy.geometry.picogk_backend import ensure_helper
from madphy.geometry.project import BenchmarkProject

pytestmark = pytest.mark.slow


def _project(**geometry: object) -> BenchmarkProject:
    return BenchmarkProject.model_validate(
        {
            "schema_version": "1",
            "domain": "geometry_benchmark",
            "name": "slow",
            "geometry": geometry,
        }
    )


def test_cadquery_build_case_a(tmp_path: Path) -> None:
    pytest.importorskip("cadquery")
    res = build_geometry(_project(kernel="cadquery", fallback_to_cadquery=False), tmp_path)
    mc = res.summary["mesh_check"]
    assert res.ok, res.summary["attempts"]
    assert mc["watertight_raw"] and mc["genus"] == [1, 1]
    assert abs(mc["volume_error_pct"]) < 0.05
    assert res.summary["step"]


@pytest.mark.skipif(shutil.which("dotnet") is None, reason="needs the .NET 10 SDK")
def test_picogk_helper_smoke(tmp_path: Path) -> None:
    exe = ensure_helper()
    proc = subprocess.run([str(exe), "-", str(tmp_path), "0.5", "smoke"], capture_output=True)
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "sphere.stl").stat().st_size > 84
