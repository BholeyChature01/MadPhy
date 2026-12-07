"""PicoGK (voxel / implicit) backend: runs the C# helper in ``tools/picogk_helper``.

PicoGK is C#-only, so the helper (official PicoGK NuGet package, .NET 10) reads a JSON job
from :func:`madphy.geometry.benchmark.job` and writes ``part.stl`` and ``metrics.json``.
It is built with ``dotnet build`` on first use.

shortcut: the helper is found relative to the source tree, so this works from a repo checkout
(editable install) only; ship a prebuilt helper when madphy is packaged.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from madphy.core.errors import GeometryError

__all__ = ["HELPER_DIR", "ensure_helper"]

HELPER_DIR = Path(__file__).resolve().parents[3] / "tools" / "picogk_helper"
_EXE = (
    HELPER_DIR
    / "bin"
    / "Release"
    / "net10.0"
    / ("KernelEval.exe" if sys.platform == "win32" else "KernelEval")
)


def ensure_helper(log: Callable[[str], None] = print) -> Path:
    """Path to the built helper, (re)building it with the .NET SDK if missing or stale."""
    sources = [*HELPER_DIR.glob("*.cs"), *HELPER_DIR.glob("*.csproj")]
    if _EXE.is_file() and all(f.stat().st_mtime <= _EXE.stat().st_mtime for f in sources):
        return _EXE
    if not (HELPER_DIR / "KernelEval.csproj").is_file():
        raise GeometryError(f"PicoGK helper source not found at {HELPER_DIR}")
    dotnet = shutil.which("dotnet")
    if dotnet is None:
        raise GeometryError(
            "PicoGK needs the .NET 10 SDK (winget install Microsoft.DotNet.SDK.10), "
            "or choose the CadQuery kernel"
        )
    log("building the PicoGK helper (first use or source changed)...")
    proc = subprocess.run(
        [dotnet, "build", str(HELPER_DIR), "-c", "Release", "-v", "q"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not _EXE.is_file():
        raise GeometryError(f"building the PicoGK helper failed:\n{proc.stdout[-2000:]}")
    return _EXE
