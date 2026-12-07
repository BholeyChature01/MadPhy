"""Project file: kernel and voxel settings for a geometry build."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from madphy.core.errors import SpecError
from madphy.core.units import magnitude_in
from madphy.geometry.project import BenchmarkProject, load_project, save_project

MINIMAL = {"schema_version": "1", "domain": "geometry_benchmark", "name": "bench"}


def _write(tmp_path: Path, data: dict[str, object]) -> Path:
    p = tmp_path / "project.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_defaults_are_picogk_at_0p1_mm(tmp_path: Path) -> None:
    proj = load_project(_write(tmp_path, MINIMAL))
    g = proj.geometry
    assert proj.case == "A"
    assert g.kernel == "picogk"
    assert magnitude_in(g.voxel_size, "mm") == pytest.approx(0.1)
    assert g.loft_stations == 24
    assert g.memory_budget_gb is None
    assert g.fallback_to_cadquery is True


@pytest.mark.parametrize(
    "geometry",
    [
        {"voxel_size": "0 mm"},
        {"voxel_size": "-0.1 mm"},
        {"voxel_size": "0.1 s"},
        {"stl_tolerance": "0 mm"},
        {"kernel": "openvdb"},
        {"loft_stations": 12},
        {"memory_budget_gb": 0},
        {"unknown": 1},
    ],
)
def test_invalid_settings_rejected(tmp_path: Path, geometry: dict[str, object]) -> None:
    with pytest.raises(SpecError):
        load_project(_write(tmp_path, {**MINIMAL, "geometry": geometry}))


def test_save_load_round_trip(tmp_path: Path) -> None:
    proj = BenchmarkProject.model_validate(
        {
            **MINIMAL,
            "case": "B",
            "geometry": {"kernel": "cadquery", "voxel_size": "0.2 mm", "memory_budget_gb": 8},
        }
    )
    p = tmp_path / "out.json"
    save_project(proj, p)
    assert load_project(p) == proj
