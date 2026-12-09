"""Run a CFD case on demand: export (plugin hook), run SU2, compare (Phase 7).

Nothing here starts on its own: ``run_cfd`` is called by the desktop window's Run CFD button or
by ``madphy cfd run``. SU2 is the user's install (``find_su2``); a stop event kills it. Mesh
levels refine by 2 in both directions from a processor-friendly coarse default, so the same
design can be rerun finer to see the grid error.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from madphy.core.errors import MadPhyError
from madphy.core.plugin import get_plugin
from madphy.core.run import load_run_design

__all__ = ["MESH_LEVELS", "CfdRun", "find_su2", "run_cfd", "run_su2"]

# Discretization settings (axial cells, radial cells), refinement ratio 2; not physics.
MESH_LEVELS: dict[str, tuple[int, int]] = {
    "coarse": (100, 16),
    "medium": (200, 32),
    "fine": (400, 64),
    "extra fine": (800, 128),
}
SU2_ENV = "MADPHY_SU2_CFD"
CONFIG = "nozzle.cfg"


@dataclass(frozen=True)
class CfdRun:
    case_dir: Path
    comparison: Any  # the plugin's comparison result (rows, tolerance_pct, passed)


def find_su2(explicit: str | None) -> list[str]:
    """The SU2_CFD command: ``explicit``, else ``$MADPHY_SU2_CFD``, else ``SU2_CFD`` on PATH."""
    for candidate in (explicit, os.environ.get(SU2_ENV)):
        if candidate:
            if not Path(candidate).is_file():
                raise MadPhyError(f"SU2_CFD not found at {candidate}")
            return [candidate]
    found = shutil.which("SU2_CFD")
    if found is None:
        raise MadPhyError(
            f"SU2_CFD not found: give its path, set {SU2_ENV}, or put it on PATH "
            "(SU2 is not bundled; su2code.github.io)"
        )
    return [found]


def run_su2(
    case_dir: Path,
    command: Sequence[str],
    *,
    log: Callable[[str], None],
    cancel: threading.Event | None = None,
) -> None:
    """Run ``command nozzle.cfg`` in ``case_dir``, streaming its output; stop on ``cancel``."""
    threads = str(max(1, (os.cpu_count() or 2) // 2))  # leave half the cores free
    args = [*command, "-t", threads, CONFIG] if len(command) == 1 else [*command, CONFIG]
    log(f"running: {' '.join(args)} (in {case_dir})")
    with (case_dir / "su2.log").open("w", encoding="utf-8") as out:
        proc = subprocess.Popen(
            args,
            cwd=case_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        stopped = threading.Event()

        def watch() -> None:
            while proc.poll() is None:
                if cancel is not None and cancel.wait(0.2):
                    stopped.set()
                    proc.kill()
                    return

        threading.Thread(target=watch, daemon=True).start()
        assert proc.stdout is not None
        for line in proc.stdout:
            out.write(line)
            log(line.rstrip())
        code = proc.wait()
    if stopped.is_set():
        raise MadPhyError(f"CFD stopped by the user ({case_dir}); results are incomplete")
    if code != 0:
        raise MadPhyError(f"SU2 failed with exit code {code}; see {case_dir / 'su2.log'}")


def run_cfd(
    run_dir: str | Path,
    *,
    level: str,
    su2_command: Sequence[str],
    log: Callable[[str], None],
    iterations: int = 5000,
    cancel: threading.Event | None = None,
    tolerance_pct: float | None = None,
) -> CfdRun:
    """Export the design run's CFD case at a mesh level, run SU2 and compare."""
    if level not in MESH_LEVELS:
        raise MadPhyError(f"unknown mesh level {level!r}; choose from {', '.join(MESH_LEVELS)}")
    rd = Path(run_dir)
    design, _ = load_run_design(rd)
    plugin = get_plugin(design.plugin)
    exporter = getattr(plugin, "cfd_export", None)
    comparer = getattr(plugin, "cfd_compare", None)
    if exporter is None or comparer is None:
        raise MadPhyError(f"plugin {design.plugin!r} has no CFD export")
    n_axial, n_radial = MESH_LEVELS[level]
    case = rd / "cfd" / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{level.replace(' ', '-')}"
    exporter(
        design, case, n_axial=n_axial, n_radial=n_radial, iterations=iterations, source=rd.name
    )
    log(f"case written: {case} ({level} mesh, {n_axial} x {n_radial} cells)")
    run_su2(case, su2_command, log=log, cancel=cancel)
    surface = case / "surface_flow.csv"
    if not surface.is_file():
        raise MadPhyError(f"SU2 finished but wrote no {surface.name}; see {case / 'su2.log'}")
    return CfdRun(case, comparer(case, surface, tolerance_pct=tolerance_pct))
