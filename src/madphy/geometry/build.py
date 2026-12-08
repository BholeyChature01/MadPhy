"""Build geometry with the chosen kernel, check the mesh, write ``geometry.json``.

Two entry points: ``build_geometry`` (the ADR-0003 benchmark section) and ``build_parts``
(any list of :class:`~madphy.geometry.parts.RevolvedPart`, e.g. from a plugin's
``geometry_builder``).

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

from madphy.core.errors import GeometryError
from madphy.core.plugin import get_plugin
from madphy.core.run import load_run_design
from madphy.core.units import magnitude_in
from madphy.geometry.benchmark import job, load_case, reference_cavity_volume, reference_volume
from madphy.geometry.kernel_choice import BUDGET_FRACTION, choose_backend
from madphy.geometry.meshcheck import check_stl_full
from madphy.geometry.parts import RevolvedPart, Solids, parts_job
from madphy.geometry.picogk_backend import ensure_helper
from madphy.geometry.project import BenchmarkProject, GeometrySettings, Kernel, save_project
from madphy.geometry.watchdog import physical_memory_gb, run_watched

__all__ = [
    "BackendRun",
    "BuildResult",
    "build_geometry",
    "build_parts",
    "build_run_geometry",
    "default_budget_gb",
]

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
    returncode: int | None = None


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


# Windows STATUS_ACCESS_VIOLATION (0xC0000005) as an unsigned exit code. PicoGK's native code
# crashed this way once in three featured-engine builds (2026-12-08); rerunning the same job passed.
ACCESS_VIOLATION = 0xC0000005


def _run_backend(
    backend: Kernel,
    job_data: dict[str, Any],
    cadquery_input: Path | None,
    voxel_mm: float,
    out_dir: Path,
    budget_gb: float,
    log: Log,
    cancel: threading.Event | None,
) -> BackendRun:
    """Run one kernel on ``job_data`` (CadQuery reads ``cadquery_input`` instead, if given)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    env: dict[str, str] | None = None
    job_path = out_dir / "job.json"
    job_path.write_text(json.dumps(job_data), encoding="utf-8")
    (out_dir / "metrics.json").unlink(missing_ok=True)  # a retry must not read the last run's
    if backend == "picogk":
        exe = ensure_helper(log)
        cmd = [str(exe), str(job_path), str(out_dir), f"{voxel_mm:g}"]
    else:
        py, env = _python_cmd()
        source = cadquery_input or job_path
        cmd = [*py, "-m", "madphy.geometry.cadquery_backend", str(source), str(out_dir)]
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
        backend,
        ok,
        error,
        stl,
        step,
        m,
        w.peak_gb,
        w.killed_for_memory,
        w.cancelled,
        w.wall_s,
        w.returncode,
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


def _build(
    settings: GeometrySettings,
    run_dir: Path,
    job_data: dict[str, Any],
    mesh_summary: Callable[[Path], dict[str, Any]],
    *,
    label: str,
    log: Log,
    cancel: threading.Event | None,
    cadquery_input: Callable[[Path], Path] | None = None,
    area_mm2: float | None = None,
) -> BuildResult:
    """Kernel choice, PicoGK-then-CadQuery fallback, mesh check and ``geometry.json``."""
    g = settings
    budget = g.memory_budget_gb or default_budget_gb()
    choice = choose_backend(g, budget, area_mm2)
    log(f"kernel: {choice.backend} ({choice.reason})")
    voxel = magnitude_in(g.voxel_size, "mm")

    def attempt(backend: Kernel) -> BackendRun:
        out = run_dir / backend
        out.mkdir(parents=True, exist_ok=True)
        cq_in = cadquery_input(out) if cadquery_input and backend == "cadquery" else None
        return _run_backend(backend, job_data, cq_in, voxel, out, budget, log, cancel)

    attempts = [attempt(choice.backend)]
    retried = attempts[0].backend == "picogk" and attempts[0].returncode == ACCESS_VIOLATION
    if retried:
        log("PicoGK crashed (native access violation); retrying once")
        attempts.append(attempt("picogk"))
    first = attempts[-1]
    if first.backend == "picogk" and not (first.ok or first.cancelled) and g.fallback_to_cadquery:
        log(f"PicoGK failed ({first.error}); falling back to CadQuery")
        attempts.append(attempt("cadquery"))
    final = attempts[-1]

    summary: dict[str, Any] = {
        "label": label,
        "requested_kernel": g.kernel,
        "voxel_size_mm": voxel,
        "memory_budget_gb": budget,
        "choice": asdict(choice),
        "backend_used": final.backend if final.ok else None,
        "fallback": final.ok and final.backend != g.kernel,
        "picogk_retried": retried,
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
        summary["mesh_check"] = mesh_summary(final.stl)
    (run_dir / "geometry.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    mc = summary["mesh_check"]
    ok = bool(final.ok and mc and mc["watertight"] and mc.get("components_ok", True))
    log(f"{'done' if ok else 'FAILED'}: {run_dir}")
    return BuildResult(run_dir, ok, summary)


def build_geometry(
    project: BenchmarkProject,
    runs_dir: str | Path,
    *,
    log: Log = print,
    cancel: threading.Event | None = None,
) -> BuildResult:
    """Build the benchmark section; write ``<runs_dir>/<stamp>_<name>/`` with ``geometry.json``.

    Raises:
        GeometryError: PicoGK is over budget with fallback off, or its helper cannot be built.
    """
    run_dir = Path(runs_dir) / f"{datetime.now():%Y%m%d-%H%M%S}_{project.name}"
    run_dir.mkdir(parents=True, exist_ok=False)
    save_project(project, run_dir / "project.json")

    def cq_input(out: Path) -> Path:
        save_project(project, out / "project.json")
        return out / "project.json"

    res = _build(
        project.geometry,
        run_dir,
        job(load_case(), project.case),
        lambda stl: _mesh_summary(stl, project),
        label=LABEL,
        log=log,
        cancel=cancel,
        cadquery_input=cq_input,
    )
    res.summary.update(project=project.name, case=project.case)
    (run_dir / "geometry.json").write_text(json.dumps(res.summary, indent=2), encoding="utf-8")
    return res


# Fewest voxels across a feature before the build log warns. A discretization setting, not physics.
MIN_VOXELS_PER_FEATURE = 4


def _parts_mesh_summary(stl: Path, solids: Solids, voxel_mm: float) -> dict[str, Any]:
    rep = check_stl_full(stl)
    clean: dict[str, Any] = rep["degenerates_dropped"] or rep["raw"]
    ref = solids.reference_volume()
    expected = solids.components()
    # Shells enclosing less than one voxel are meshing leftovers (PicoGK leaves 12-triangle,
    # zero-volume slivers in thin channels), not bodies or cavities: a real sealed cavity or
    # loose piece encloses far more than one voxel.
    slivers = sum(abs(v) < voxel_mm**3 for v in clean["component_volumes"])
    return {
        "watertight": clean["watertight"],
        "watertight_raw": rep["raw"]["watertight"],
        "zero_area_triangles_dropped": rep["raw"]["degenerate_triangles"],
        "components": clean["components"],
        "slivers_ignored": slivers,
        "components_expected": expected,
        "components_ok": clean["components"] - slivers == expected,
        "genus": clean["genus"],
        "triangles": clean["n_triangles"],
        "volume_mm3": clean["volume"],
        "reference_volume_mm3": ref,
        "volume_error_pct": 100 * (clean["volume"] - ref) / ref,
        "reference_note": solids.reference_note if solids.cuts else "exact",
        "parts": {p.name: p.volume() for p in solids.parts},
        "cuts": {c.name: c.volume() for c in solids.cuts},
    }


def build_parts(
    parts: list[RevolvedPart] | Solids,
    settings: GeometrySettings,
    out_dir: str | Path,
    *,
    label: str,
    log: Log = print,
    cancel: threading.Event | None = None,
) -> BuildResult:
    """Build the union of ``parts`` (minus the cuts of a ``Solids``) into ``out_dir`` (created;
    must not exist).

    The mesh check expects one connected component per part (or ``expected_components``), so
    plain parts must not touch, and an enclosed cavity shows up as an extra component.
    """
    solids = parts if isinstance(parts, Solids) else Solids(list(parts))
    if settings.kernel == "picogk":
        name, size = solids.smallest_feature()
        n = size / magnitude_in(settings.voxel_size, "mm")
        if n < MIN_VOXELS_PER_FEATURE:
            log(
                f"WARNING: smallest feature ({name}, {size:.3g} mm) spans {n:.1f} PicoGK voxels, "
                f"under {MIN_VOXELS_PER_FEATURE}: it will be coarse or may close up"
            )
    run_dir = Path(out_dir)
    run_dir.mkdir(parents=True, exist_ok=False)
    tol = magnitude_in(settings.stl_tolerance, "mm")
    return _build(
        settings,
        run_dir,
        parts_job(solids, stl_tolerance_mm=tol),
        lambda stl: _parts_mesh_summary(stl, solids, magnitude_in(settings.voxel_size, "mm")),
        label=label,
        log=log,
        cancel=cancel,
        area_mm2=solids.surface_area(),
    )


def build_run_geometry(
    run_dir: str | Path,
    settings: GeometrySettings,
    *,
    log: Log = print,
    cancel: threading.Event | None = None,
    allow_failed_checks: bool = False,
) -> BuildResult:
    """Build the solids of a design run into ``<run_dir>/geometry/<stamp>/``.

    The design is re-run from the run's spec and must reproduce its stored card and pass its
    checks; the plugin's ``geometry_builder`` turns it into parts. With
    ``allow_failed_checks`` a failing design is built anyway, to look at, and stamped: the
    folder ends in ``-CHECKS-FAILED``, the label starts with "CHECKS FAILED", and
    ``NOT_FOR_MANUFACTURE.txt`` lists the failed checks.

    Raises:
        RunError: the run does not reproduce.
        GeometryError: checks failed, the domain has no geometry, or a part is invalid.
    """
    rd = Path(run_dir)
    design, report = load_run_design(rd)
    failures = report.failures()
    failed = ", ".join(r.check_id for r in failures)
    if failures and not allow_failed_checks:
        raise GeometryError(f"design checks failed ({failed}); geometry not built")
    builder = get_plugin(design.plugin).geometry_builder
    if builder is None:
        raise GeometryError(f"plugin {design.plugin!r} has no geometry builder")
    built = builder(design)
    parts = built if isinstance(built, Solids) else Solids(list(built))
    stamp = f"CHECKS FAILED ({failed}), NOT FOR MANUFACTURE; " if failures else ""
    label = (
        f"{stamp}{design.plugin} geometry from design run {rd.name} "
        f"({design.tier_claim.value}); not structurally checked"
    )
    out = rd / "geometry" / f"{datetime.now():%Y%m%d-%H%M%S}{'-CHECKS-FAILED' if failures else ''}"
    if failures:
        log(f"WARNING: {stamp}building anyway, on request")
    log(
        f"parts: {', '.join(p.name for p in parts.parts)}"
        + (f"; cuts: {', '.join(c.name for c in parts.cuts)}" if parts.cuts else "")
    )
    result = build_parts(parts, settings, out, label=label, log=log, cancel=cancel)
    if failures:
        (out / "NOT_FOR_MANUFACTURE.txt").write_text(
            "This geometry comes from a design that FAILED its checks. Look only; do not "
            "manufacture or test it.\n\n"
            + "".join(f"{r.check_id}: {r.message}\n" for r in failures),
            encoding="utf-8",
        )
    return result
