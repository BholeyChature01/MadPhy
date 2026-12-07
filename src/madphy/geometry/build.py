"""Build the benchmark section with the chosen kernel, check the mesh, write a run folder.

ADR-0003: PicoGK first; CadQuery when requested, when PicoGK is predicted to exceed the memory
budget, or when PicoGK fails or is killed by the watchdog. Every fallback is recorded in
``geometry.json`` and logged, never silent. Each kernel runs as a watched subprocess.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from madphy.core.units import magnitude_in
from madphy.geometry.benchmark import job, load_case, reference_cavity_volume, reference_volume
from madphy.geometry.kernel_choice import BUDGET_FRACTION, choose_backend
from madphy.geometry.meshcheck import check_stl_full
from madphy.geometry.picogk_backend import ensure_helper
from madphy.geometry.project import BenchmarkProject, Kernel, save_project
from madphy.geometry.watchdog import physical_memory_gb, run_watched

__all__ = ["BackendRun", "BuildResult", "build_geometry", "default_budget_gb"]

LABEL = "Benchmark test geometry (ADR-0003), not an engine design."

Log = Callable[[str], None]


@dataclass(frozen=True)
class BackendRun:
    backend: Kernel
    ok: bool
    error: str | None
    stl: Path | None
    step: Path | None
    metrics: dict[str, Any]
    peak_gb: float
    killed_for_memory: bool
    cancelled: bool
    wall_s: float


@dataclass(frozen=True)
class BuildResult:
    run_dir: Path
    ok: bool
    summary: dict[str, Any] = field(default_factory=dict)


def default_budget_gb() -> float:
    return BUDGET_FRACTION * physical_memory_gb()


def _python_cmd() -> tuple[list[str], dict[str, str]]:
    # A venv python.exe on Windows is a launcher whose child is the real interpreter, and the
    # watchdog measures only its direct child: run the base interpreter with our import path.
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    return [getattr(sys, "_base_executable", sys.executable)], env


def _run_backend(
    backend: Kernel,
    project: BenchmarkProject,
    out_dir: Path,
    budget_gb: float,
    log: Log,
    cancel: threading.Event | None,
) -> BackendRun:
    out_dir.mkdir(parents=True, exist_ok=True)
    env: dict[str, str] | None = None
    if backend == "picogk":
        exe = ensure_helper(log)
        job_path = out_dir / "job.json"
        job_path.write_text(json.dumps(job(load_case(), project.case)), encoding="utf-8")
        voxel = magnitude_in(project.geometry.voxel_size, "mm")
        cmd = [str(exe), str(job_path), str(out_dir), f"{voxel:g}"]
    else:
        save_project(project, out_dir / "project.json")
        py, env = _python_cmd()
        cmd = [*py, "-m", "madphy.geometry.cadquery_backend", str(out_dir / "project.json")]
        cmd.append(str(out_dir))
    w = run_watched(cmd, budget_gb=budget_gb, on_line=log, cancel=cancel, env=env)
    mpath = out_dir / "metrics.json"
    m: dict[str, Any] = json.loads(mpath.read_text(encoding="utf-8")) if mpath.is_file() else {}
    ok = w.returncode == 0 and m.get("ok") is True and not w.killed_for_memory and not w.cancelled
    error = None
    if w.killed_for_memory:
        error = f"killed: memory passed the {budget_gb:.1f} GB budget"
    elif w.cancelled:
        error = "cancelled"
    elif not ok:
        error = m.get("error") or f"exited with code {w.returncode}: {w.stderr[-500:]}"
    stl = Path(m["stl_path"]) if ok and m.get("stl_path") else None
    step = Path(m["step_path"]) if ok and m.get("step_path") else None
    return BackendRun(
        backend, ok, error, stl, step, m, w.peak_gb, w.killed_for_memory, w.cancelled, w.wall_s
    )


def _mesh_summary(stl: Path, project: BenchmarkProject) -> dict[str, Any]:
    rep = check_stl_full(stl)
    # Zero-area triangles add no surface; PicoGK meshes always have some (ADR-0003 finding 3).
    clean: dict[str, Any] = rep["degenerates_dropped"] or rep["raw"]
    case = load_case()
    ref_solid = reference_volume(case, project.case)
    ref_cavity = reference_cavity_volume(case)
    cavity = -sum(v for v in clean["component_volumes"] if v < 0)
    return {
        "watertight": clean["watertight"],
        "watertight_raw": rep["raw"]["watertight"],
        "zero_area_triangles_dropped": rep["raw"]["degenerate_triangles"],
        "components": clean["components"],
        "genus": clean["genus"],
        "triangles": clean["n_triangles"],
        "volume_mm3": clean["volume"],
        "volume_error_pct": 100 * (clean["volume"] - ref_solid) / ref_solid,
        "cavity_volume_error_pct": 100 * (cavity - ref_cavity) / ref_cavity,
        "reference_volume_mm3": ref_solid,
        "reference_cavity_volume_mm3": ref_cavity,
        "raw": rep["raw"],
    }


def build_geometry(
    project: BenchmarkProject,
    runs_dir: str | Path,
    *,
    log: Log = print,
    cancel: threading.Event | None = None,
) -> BuildResult:
    """Build ``project`` and write ``<runs_dir>/<stamp>_<name>/`` with ``geometry.json``.

    Raises:
        GeometryError: PicoGK is over budget with fallback off, or its helper cannot be built.
    """
    g = project.geometry
    budget = g.memory_budget_gb or default_budget_gb()
    choice = choose_backend(g, budget)
    run_dir = Path(runs_dir) / f"{datetime.now():%Y%m%d-%H%M%S}_{project.name}"
    run_dir.mkdir(parents=True, exist_ok=False)
    save_project(project, run_dir / "project.json")
    log(f"kernel: {choice.backend} ({choice.reason})")

    def attempt(backend: Kernel) -> BackendRun:
        return _run_backend(backend, project, run_dir / backend, budget, log, cancel)

    attempts = [attempt(choice.backend)]
    first = attempts[0]
    if first.backend == "picogk" and not (first.ok or first.cancelled) and g.fallback_to_cadquery:
        log(f"PicoGK failed ({first.error}); falling back to CadQuery")
        attempts.append(attempt("cadquery"))
    final = attempts[-1]

    summary: dict[str, Any] = {
        "label": LABEL,
        "project": project.name,
        "case": project.case,
        "requested_kernel": g.kernel,
        "voxel_size_mm": magnitude_in(g.voxel_size, "mm"),
        "memory_budget_gb": budget,
        "choice": asdict(choice),
        "backend_used": final.backend if final.ok else None,
        "fallback": final.ok and final.backend != g.kernel,
        "built": final.ok,
        "stl": str(final.stl) if final.stl else None,
        "step": str(final.step) if final.step else None,
        "attempts": [
            {k: str(v) if isinstance(v, Path) else v for k, v in asdict(a).items()}
            for a in attempts
        ],
        "mesh_check": None,
    }
    if final.ok and final.stl is not None:
        log("stage: mesh check")
        summary["mesh_check"] = _mesh_summary(final.stl, project)
    (run_dir / "geometry.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    ok = bool(final.ok and summary["mesh_check"] and summary["mesh_check"]["watertight"])
    log(f"{'done' if ok else 'FAILED'}: {run_dir}")
    return BuildResult(run_dir, ok, summary)
