"""Solids about the x axis and the cuts made in them: what a geometry builder hands a kernel.

A ``RevolvedPart`` is the region between two radius profiles r_in(x) <= r_out(x), revolved
360 degrees. Profiles are piecewise linear in mm, which both kernels reproduce exactly (PicoGK
interpolates linearly; CadQuery revolves the polygon), so ``volume()`` is the exact reference
for the mesh check. A solid body (a plug) has r_in = 0.

Cuts (removed from the union of the parts): a ``RevolvedPart`` (a ring cavity), a
``ChannelArray`` (N annular-sector channels between r_in(x) and r_out(x), each of angular width
phi(x) = 2 pi / N - rib_width / r_in(x), so the rib is ``rib_width`` wide at r_in) and a
``Hole`` (straight cylinder). Angles are measured from +y towards +z. A builder returns either a
list of parts or a ``Solids``; this module knows nothing about engines.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from madphy.core.errors import GeometryError

__all__ = ["ChannelArray", "Cut", "Hole", "RevolvedPart", "Solids", "cut_from_json", "parts_job"]

_GAUSS = np.polynomial.legendre.leggauss(8)


def _integrate(
    f: Callable[[NDArray[np.float64]], NDArray[np.float64]], xs: NDArray[np.float64]
) -> float:
    """Integral of ``f`` over [xs[0], xs[-1]], 8-point Gauss-Legendre on 16 pieces per interval."""
    g, w = _GAUSS
    edges = np.concatenate([np.linspace(a, b, 17)[:-1] for a, b in itertools.pairwise(xs)])
    edges = np.append(edges, xs[-1])
    a, b = edges[:-1, None], edges[1:, None]
    pts = 0.5 * (b - a) * g + 0.5 * (a + b)
    return float(np.sum(0.5 * (b - a) * w * f(pts)))


def _profile_problems(x: NDArray[np.float64], *arrays: NDArray[np.float64]) -> list[str]:
    if not (x.ndim == 1 and len(x) >= 2 and all(a.shape == x.shape for a in arrays)):
        return ["x and the radius profiles must be 1-D with equal length >= 2"]
    if not np.all(np.isfinite(np.concatenate([x, *arrays]))):
        return ["non-finite coordinates"]
    if not np.all(np.diff(x) > 0):
        return ["x must be strictly increasing"]
    return []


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

    def surface_area(self) -> float:
        """Inner and outer cone frusta plus the two end annuli, mm^2."""

        def lateral(r: NDArray[np.float64]) -> float:
            return float(np.sum(math.pi * (r[:-1] + r[1:]) * np.hypot(np.diff(self.x), np.diff(r))))

        ends = sum(math.pi * (self.r_out[i] ** 2 - self.r_in[i] ** 2) for i in (0, -1))
        return lateral(self.r_out) + lateral(self.r_in) + float(ends)

    def to_json(self) -> dict[str, Any]:
        return {
            "kind": "revolved",
            "name": self.name,
            "x": self.x.tolist(),
            "r_in": self.r_in.tolist(),
            "r_out": self.r_out.tolist(),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> RevolvedPart:
        arr = {k: np.asarray(data[k], dtype=np.float64) for k in ("x", "r_in", "r_out")}
        return cls(str(data["name"]), **arr)


@dataclass(frozen=True, eq=False)
class ChannelArray:
    """``count`` annular-sector channels between ``r_in`` and ``r_out`` over ``x`` (mm), the
    first centred at angle ``theta0`` (rad), ribs ``rib_width`` wide at ``r_in``."""

    name: str
    x: NDArray[np.float64]
    r_in: NDArray[np.float64]
    r_out: NDArray[np.float64]
    count: int
    rib_width: float
    theta0: float = 0.0

    def __post_init__(self) -> None:
        problems = _profile_problems(self.x, self.r_in, self.r_out)
        if self.count < 1:
            problems.append("count must be >= 1")
        if not self.rib_width >= 0:
            problems.append("rib_width must be >= 0")
        if not problems:
            if np.any(self.r_in <= 0) or np.any(self.r_in >= self.r_out):
                problems.append("need 0 < r_in < r_out everywhere")
            elif np.any(self.phi() <= 0):
                problems.append("rib_width leaves no channel (2 pi r_in / count <= rib_width)")
        if problems:
            raise GeometryError(f"channels {self.name!r}: " + "; ".join(problems))

    def phi(self, x: NDArray[np.float64] | None = None) -> NDArray[np.float64]:
        """Angular width of one channel [rad] at the profile points (or at ``x``)."""
        ri = self.r_in if x is None else np.interp(x, self.x, self.r_in)
        return np.asarray(2.0 * math.pi / self.count - self.rib_width / ri)

    def area(self, x: NDArray[np.float64], r_lo: Any = 0.0, r_hi: Any = math.inf) -> Any:
        """Cross-section area of all channels at ``x``, clipped to r_lo <= r <= r_hi."""
        a = np.maximum(np.interp(x, self.x, self.r_in), r_lo)
        b = np.minimum(np.interp(x, self.x, self.r_out), r_hi)
        return 0.5 * self.count * self.phi(x) * np.where(b > a, b * b - a * a, 0.0)

    def volume(self) -> float:
        return _integrate(self.area, self.x)

    def surface_area(self) -> float:
        """Channel walls (floor, roof, two sides) over their axial length, mm^2 (slope ignored)."""
        per = self.count * (self.phi() * (self.r_in + self.r_out) + 2.0 * (self.r_out - self.r_in))
        return float(np.sum(0.5 * (per[:-1] + per[1:]) * np.diff(self.x)))

    def to_json(self) -> dict[str, Any]:
        return {
            "kind": "channels",
            "name": self.name,
            "x": self.x.tolist(),
            "r_in": self.r_in.tolist(),
            "r_out": self.r_out.tolist(),
            "count": self.count,
            "rib_width": self.rib_width,
            "theta0": self.theta0,
        }


@dataclass(frozen=True, eq=False)
class Hole:
    """Straight cylinder of ``diameter`` from ``start`` to ``end`` (x, y, z in mm)."""

    name: str
    start: tuple[float, float, float]
    end: tuple[float, float, float]
    diameter: float

    def __post_init__(self) -> None:
        if not (
            self.diameter > 0
            and self.length() > 0
            and np.all(np.isfinite([*self.start, *self.end]))
        ):
            raise GeometryError(f"hole {self.name!r}: need diameter > 0 and distinct finite ends")

    def length(self) -> float:
        return float(np.linalg.norm(np.subtract(self.end, self.start)))

    def volume(self) -> float:
        return math.pi * self.diameter**2 / 4.0 * self.length()

    def surface_area(self) -> float:
        return math.pi * self.diameter * self.length()

    def to_json(self) -> dict[str, Any]:
        return {
            "kind": "hole",
            "name": self.name,
            "start": list(self.start),
            "end": list(self.end),
            "diameter": self.diameter,
        }


Cut = RevolvedPart | ChannelArray | Hole


def cut_from_json(data: dict[str, Any]) -> Cut:
    kind = data["kind"]
    if kind == "revolved":
        return RevolvedPart.from_json(data)
    if kind == "channels":
        arr = {k: np.asarray(data[k], dtype=np.float64) for k in ("x", "r_in", "r_out")}
        return ChannelArray(
            str(data["name"]),
            **arr,
            count=int(data["count"]),
            rib_width=float(data["rib_width"]),
            theta0=float(data["theta0"]),
        )
    if kind == "hole":
        start, end = (tuple(float(v) for v in data[k]) for k in ("start", "end"))
        return Hole(str(data["name"]), start, end, float(data["diameter"]))  # type: ignore[arg-type]
    raise GeometryError(f"unknown cut kind {kind!r}")


@dataclass(frozen=True)
class Solids:
    """Union of ``parts`` minus ``cuts``. Overlapping parts fuse, so a builder states how many
    separate bodies to expect (default: one per part); an enclosed cavity adds one more."""

    parts: Sequence[RevolvedPart]
    cuts: Sequence[Cut] = field(default_factory=tuple)
    expected_components: int | None = None

    def components(self) -> int:
        return len(self.parts) if self.expected_components is None else self.expected_components

    def reference_volume(self) -> float:
        """Parts minus cuts. Channel/ring overlaps are counted once; hole overlaps with other
        cuts and overlaps between parts are not corrected (see ``reference_note``)."""
        vol = sum(p.volume() for p in self.parts) - sum(c.volume() for c in self.cuts)
        rings = [c for c in self.cuts if isinstance(c, RevolvedPart)]
        for ch in (c for c in self.cuts if isinstance(c, ChannelArray)):
            for ring in rings:
                lo, hi = max(ring.x[0], ch.x[0]), min(ring.x[-1], ch.x[-1])
                if hi <= lo:
                    continue
                inner = np.concatenate([ring.x, ch.x])
                xs = np.unique(np.concatenate([[lo, hi], inner[(inner > lo) & (inner < hi)]]))

                def f(
                    x: NDArray[np.float64], ring: RevolvedPart = ring, ch: ChannelArray = ch
                ) -> Any:
                    return ch.area(
                        x, np.interp(x, ring.x, ring.r_in), np.interp(x, ring.x, ring.r_out)
                    )

                vol += _integrate(f, xs)
        return vol

    def surface_area(self) -> float:
        """Sum over parts and cuts, overlaps not removed: a size measure for memory prediction,
        not an exact area of the built body, mm^2."""
        return sum(c.surface_area() for c in [*self.parts, *self.cuts])

    def smallest_feature(self) -> tuple[str, float]:
        """Thinnest part wall, channel width or height, ring thickness or hole diameter [mm]."""
        sizes: list[tuple[str, float]] = []
        for p in [*self.parts, *(c for c in self.cuts if isinstance(c, RevolvedPart))]:
            inner = p.r_in[1:-1] if p.r_in[0] == 0 else p.r_in  # skip closed ends of a plug
            wall = (p.r_out[1:-1] if p.r_in[0] == 0 else p.r_out) - inner
            if wall.size:
                sizes.append((f"{p.name} thickness", float(wall.min())))
        for c in self.cuts:
            if isinstance(c, ChannelArray):
                sizes.append((f"{c.name} width", float((c.phi() * c.r_in).min())))
                sizes.append((f"{c.name} height", float((c.r_out - c.r_in).min())))
            elif isinstance(c, Hole):
                sizes.append((f"{c.name} diameter", c.diameter))
        return min(sizes, key=lambda t: t[1], default=("no thin feature", math.inf))

    reference_note = (
        "parts minus cuts; channel/ring overlaps counted once; hole overlaps with other cuts "
        "and part/part overlaps not corrected"
    )


def parts_job(parts: Sequence[RevolvedPart] | Solids, *, stl_tolerance_mm: float) -> dict[str, Any]:
    """Kernel job file (JSON-serializable): the union of the parts minus the cuts is built."""
    solids = parts if isinstance(parts, Solids) else Solids(list(parts))
    if not solids.parts:
        raise GeometryError("no parts to build")
    return {
        "mode": "parts",
        "stl_tolerance_mm": stl_tolerance_mm,
        "parts": [p.to_json() for p in solids.parts],
        "cuts": [c.to_json() for c in solids.cuts],
        "expected_components": solids.components(),
    }
