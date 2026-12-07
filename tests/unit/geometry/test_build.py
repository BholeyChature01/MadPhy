"""Build flow with fake kernels: fallback, flags and mesh check land in geometry.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from madphy.geometry import build as build_mod
from madphy.geometry.build import BackendRun, build_geometry
from madphy.geometry.meshcheck import write_stl
from madphy.geometry.project import BenchmarkProject, Kernel
from tests.unit.geometry.test_meshcheck import CUBE_F, CUBE_V


def _project(**geometry: Any) -> BenchmarkProject:
    return BenchmarkProject.model_validate(
        {
            "schema_version": "1",
            "domain": "geometry_benchmark",
            "name": "bench",
            "geometry": {"memory_budget_gb": 14, **geometry},
        }
    )


def _fake(picogk_ok: bool, calls: list[str]) -> Any:
    def run(backend: Kernel, project: Any, out_dir: Path, budget_gb: float, log: Any, cancel: Any):
        calls.append(backend)
        out_dir.mkdir(parents=True, exist_ok=True)
        if backend == "picogk" and not picogk_ok:
            return BackendRun(
                backend,
                False,
                "killed: memory passed the budget",
                None,
                None,
                {},
                budget_gb + 1,
                True,
                False,
                1.0,
            )
        stl = out_dir / "part.stl"
        write_stl(stl, CUBE_V, CUBE_F)
        return BackendRun(backend, True, None, stl, None, {"ok": True}, 1.0, False, False, 1.0)

    return run


@pytest.mark.parametrize("picogk_ok", [True, False])
def test_picogk_first_then_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, picogk_ok: bool
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(build_mod, "_run_backend", _fake(picogk_ok, calls))
    lines: list[str] = []
    res = build_geometry(_project(), tmp_path, log=lines.append)
    summary = json.loads((res.run_dir / "geometry.json").read_text(encoding="utf-8"))

    assert calls == (["picogk"] if picogk_ok else ["picogk", "cadquery"])
    assert summary["backend_used"] == calls[-1]
    assert summary["fallback"] is (not picogk_ok)
    assert summary["built"] is True
    assert summary["mesh_check"]["watertight"] is True
    assert summary["mesh_check"]["genus"] == [0]
    assert res.ok
    if not picogk_ok:
        assert summary["attempts"][0]["killed_for_memory"] is True
        assert any("falling back to CadQuery" in line for line in lines)
    assert (res.run_dir / "project.json").is_file()


def test_no_fallback_when_disabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(build_mod, "_run_backend", _fake(False, calls))
    res = build_geometry(_project(fallback_to_cadquery=False), tmp_path, log=lambda _: None)
    summary = json.loads((res.run_dir / "geometry.json").read_text(encoding="utf-8"))
    assert calls == ["picogk"]
    assert not res.ok and summary["built"] is False and summary["mesh_check"] is None
