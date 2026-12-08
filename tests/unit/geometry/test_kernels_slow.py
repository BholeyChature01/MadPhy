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


def _featured_tube(ports: bool) -> object:
    """20 mm tube (r 5..10): 6 channels (r 6..7) joining two rings (r 6..8), each ring with a
    radial port to the outside; without ports the channels and rings are an enclosed cavity."""
    import numpy as np

    from madphy.geometry.parts import ChannelArray, Hole, RevolvedPart, Solids

    a = lambda *v: np.array(v, dtype=np.float64)  # noqa: E731
    body = RevolvedPart("tube", a(0, 20), a(5, 5), a(10, 10))
    rings = [RevolvedPart(f"ring{i}", a(x, x + 2), a(6, 6), a(8, 8)) for i, x in ((0, 2), (1, 16))]
    ch = ChannelArray("ch", a(3, 17), a(6, 6), a(7, 7), count=6, rib_width=1.0)
    holes = [Hole(f"port{i}", (x, 0.0, 7.0), (x, 0.0, 11.0), 1.0) for i, x in ((0, 3.0), (1, 17.0))]
    return Solids([body], [*rings, ch, *(holes if ports else [])], expected_components=1)


@pytest.mark.parametrize("kernel", ["cadquery", "picogk"])
def test_featured_tube_is_one_watertight_body(kernel: str, tmp_path: Path) -> None:
    from madphy.geometry.build import build_parts
    from madphy.geometry.project import GeometrySettings

    if kernel == "cadquery":
        pytest.importorskip("cadquery")
    elif shutil.which("dotnet") is None:
        pytest.skip("needs the .NET 10 SDK")
    settings = GeometrySettings.model_validate(
        {"kernel": kernel, "voxel_size": "0.1 mm", "fallback_to_cadquery": False}
    )
    open_res = build_parts(_featured_tube(True), settings, tmp_path / "open", label="t")  # type: ignore[arg-type]
    mc = open_res.summary["mesh_check"]
    assert open_res.ok, open_res.summary["attempts"]
    assert mc["components"] == 1 and mc["watertight"]
    assert abs(mc["volume_error_pct"]) < (0.1 if kernel == "cadquery" else 2.0)
    # without ports the channels and rings are sealed inside: a second shell, build not ok
    shut = build_parts(_featured_tube(False), settings, tmp_path / "shut", label="t")  # type: ignore[arg-type]
    assert shut.summary["mesh_check"]["components"] == 2 and not shut.ok
