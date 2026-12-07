"""Solids of revolution about the x axis, the input every geometry builder hands to a kernel.

A ``RevolvedPart`` is the region between two radius profiles r_in(x) <= r_out(x), revolved
360 degrees. Profiles are piecewise linear in mm, which both kernels reproduce exactly (PicoGK
interpolates linearly; CadQuery revolves the polygon), so ``volume()`` is the exact reference
for the mesh check. A solid body (a plug) has r_in = 0. Domain plugins return a list of parts
from their ``geometry_builder``; this module knows nothing about engines.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from madphy.core.errors import GeometryError

__all__ = ["RevolvedPart", "parts_job"]


@dataclass(frozen=True, eq=False)
class RevolvedPart:
    """Axisymmetric solid between ``r_in`` and ``r_out`` over ``x`` (all in mm)."""

    name: str
    x: NDArray[np.float64]
    r_in: NDArray[np.float64]
    r_out: NDArray[np.float64]

    def __post_init__(self) -> None:
        x, ri, ro = self.x, self.r_in, self.r_out
        problems = []
        if not (x.ndim == ri.ndim == ro.ndim == 1 and len(x) == len(ri) == len(ro) >= 2):
            problems.append("x, r_in, r_out must be 1-D with equal length >= 2")
        elif not np.all(np.isfinite(np.concatenate([x, ri, ro]))):
            problems.append("non-finite coordinates")
        else:
            if not np.all(np.diff(x) > 0):
                problems.append("x must be strictly increasing")
            if np.any(ri < 0):
                problems.append("r_in must be >= 0")
            # A profile may close to a point at either end (a plug tip); inside it must be open.
            if np.any(ri > ro) or np.any(ri[1:-1] >= ro[1:-1]):
                problems.append("r_in must be < r_out (equal allowed only at the ends)")
        if problems:
            raise GeometryError(f"part {self.name!r}: " + "; ".join(problems))

    def volume(self) -> float:
        """Exact volume of the revolved piecewise-linear profile (sum of frusta), mm^3."""
        h = np.diff(self.x)

        def frusta(r: NDArray[np.float64]) -> float:
            a, b = r[:-1], r[1:]
            return float(np.sum(h * (a * a + a * b + b * b)))

        return math.pi / 3.0 * (frusta(self.r_out) - frusta(self.r_in))

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "x": self.x.tolist(),
            "r_in": self.r_in.tolist(),
            "r_out": self.r_out.tolist(),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> RevolvedPart:
        arr = {k: np.asarray(data[k], dtype=np.float64) for k in ("x", "r_in", "r_out")}
        return cls(str(data["name"]), **arr)


def parts_job(parts: list[RevolvedPart], *, stl_tolerance_mm: float) -> dict[str, Any]:
    """Kernel job file (JSON-serializable) for a list of parts; their union is built."""
    if not parts:
        raise GeometryError("no parts to build")
    return {
        "mode": "parts",
        "stl_tolerance_mm": stl_tolerance_mm,
        "parts": [p.to_json() for p in parts],
    }
