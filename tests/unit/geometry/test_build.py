"""Build flow with fake kernels: fallback, flags and mesh check land in geometry.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from madphy.geometry import build as build_mod
from madphy.geometry.build import BackendRun, build_geometry, build_parts
from madphy.geometry.meshcheck import write_stl
from madphy.geometry.parts import RevolvedPart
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


jobs: list[dict[str, Any]] = []


def _fake(picogk_ok: bool, calls: list[str]) -> Any:
    def run(
        backend: Kernel,
        job_data: dict[str, Any],
        cadquery_input: Path | None,
        voxel_mm: float,
        out_dir: Path,
        budget_gb: float,
        log: Any,
        cancel: Any,
    ) -> BackendRun:
        calls.append(backend)
        jobs.append(job_data)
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


def test_build_parts_checks_components_and_volume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(build_mod, "_run_backend", _fake(True, calls))
    jobs.clear()
    # the fake kernel writes a unit cube; a 1 mm^3 cylinder makes the reference volume exact
    r = (1.0 / np.pi) ** 0.5
    part = RevolvedPart("c", np.array([0.0, 1.0]), np.zeros(2), np.array([r, r]))
    settings = _project().geometry
    res = build_parts([part], settings, tmp_path / "geometry", label="test", log=lambda _: None)
    mc = res.summary["mesh_check"]
    assert res.ok and mc["components_ok"] and mc["components_expected"] == 1
    assert mc["volume_error_pct"] == pytest.approx(0.0, abs=1e-9)
    assert jobs[0]["mode"] == "parts" and jobs[0]["parts"][0]["name"] == "c"
    # two parts expected, one component built: the build fails the gate
    res2 = build_parts([part, part], settings, tmp_path / "g2", label="test", log=lambda _: None)
    assert not res2.ok and res2.summary["mesh_check"]["components_ok"] is False


def test_picogk_build_warns_when_a_feature_spans_few_voxels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from madphy.geometry.parts import Hole, Solids

    monkeypatch.setattr(build_mod, "_run_backend", _fake(True, []))
    part = RevolvedPart("tube", np.array([0.0, 10.0]), np.full(2, 5.0), np.full(2, 8.0))
    pin = Hole("pin", (5.0, 0.0, 4.0), (5.0, 0.0, 9.0), 0.3)
    lines: list[str] = []
    settings = _project().geometry.model_copy(update={"kernel": "picogk"})
    build_parts(Solids([part], [pin]), settings, tmp_path / "g", label="t", log=lines.append)
    assert any("pin diameter" in ln and "3.0 PicoGK voxels" in ln for ln in lines), lines


@pytest.mark.parametrize(("side", "ok"), [(0.01, True), (0.5, False)])
def test_sub_voxel_slivers_do_not_count_as_components(
    side: float, ok: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # unit cube plus a far-away cube of the given side; 0.1 mm voxels -> 1e-3 mm^3 threshold
    extra = np.asarray(CUBE_V) * side + 5.0
    verts = np.vstack([CUBE_V, extra])
    faces = np.vstack([CUBE_F, np.asarray(CUBE_F) + len(CUBE_V)])

    def run(backend: Kernel, *a: Any, **k: Any) -> BackendRun:
        out = a[3]
        out.mkdir(parents=True, exist_ok=True)
        write_stl(out / "part.stl", verts, faces)
        return BackendRun(
            backend, True, None, out / "part.stl", None, {"ok": True}, 1.0, False, False, 1.0
        )

    monkeypatch.setattr(build_mod, "_run_backend", run)
    r = (1.0 / np.pi) ** 0.5
    part = RevolvedPart("c", np.array([0.0, 1.0]), np.zeros(2), np.array([r, r]))
    res = build_parts([part], _project().geometry, tmp_path / "g", label="t", log=lambda _: None)
    mc = res.summary["mesh_check"]
    assert mc["components"] == 2 and mc["slivers_ignored"] == (1 if ok else 0)
    assert res.ok is ok and mc["components_ok"] is ok


@pytest.mark.parametrize(("crashes", "built"), [(1, True), (2, False)])
def test_picogk_native_crash_is_retried_once(
    crashes: int, built: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    ok_run = _fake(True, calls)

    def run(backend: Kernel, *args: Any) -> BackendRun:
        if backend == "picogk" and calls.count("picogk") < crashes:
            calls.append(backend)
            err = f"exited with code {build_mod.ACCESS_VIOLATION}"
            return BackendRun(
                backend,
                False,
                err,
                None,
                None,
                {},
                1.0,
                False,
                False,
                1.0,
                build_mod.ACCESS_VIOLATION,
            )
        return ok_run(backend, *args)  # type: ignore[no-any-return]

    monkeypatch.setattr(build_mod, "_run_backend", run)
    lines: list[str] = []
    res = build_geometry(_project(fallback_to_cadquery=False), tmp_path, log=lines.append)
    assert calls == ["picogk", "picogk"] and res.ok is built
    assert res.summary["picogk_retried"] is True and len(res.summary["attempts"]) == 2
    assert any("retrying once" in ln for ln in lines)
