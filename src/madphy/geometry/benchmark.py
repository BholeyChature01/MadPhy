"""Benchmark nozzle section (TEST GEOMETRY, not a design; ADR-0003).

Resolves ``benchmark_section.json`` into sampled tables both kernels consume, plus reference
volumes.

Coordinates: x is the nozzle axis (x = 0 at the throat), r is radial and theta is azimuthal.

* Wall contour r_w(x): chamber cylinder, a blend arc, a converging cone, an upstream throat
  arc, a downstream throat arc, then a diverging cone. Each piece is tangent to the next (C1).
* Layers are radial offsets: r1 = r_w + liner, r2 = r1 + channel height, r_out = r2 + closeout.
* Channel k is the set {x in [x_cs, x_ce], r1 < r < r2, |theta - theta_c(x) - 2 pi k/N| <
  phi(x)/2}, with phi(x) = 2 pi/N - land / r_mid(x). Case A has theta_c = 0 (axial). Case B
  integrates d theta / ds = tan(beta) / r_mid along the r_mid meridian (helical).
* The manifold is the full annulus r1 < r < r2 for x in [x_m0, x_m1].

The channel volume does not depend on theta_c, so cases A and B share one reference volume.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np

CASE_JSON = Path(__file__).with_name("benchmark_section.json")
Variant = Literal["A", "B"]


@dataclass
class Contour:
    """Piecewise analytic wall radius r_w(x)."""

    p: dict[str, float]
    breakpoints: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        p = self.p
        rt, rc = p["throat_radius"], p["chamber_radius"]
        tc = math.radians(p["converging_half_angle_deg"])
        te = math.radians(p["diverging_half_angle_deg"])
        self.R1 = p["throat_upstream_arc_factor"] * rt
        self.R2 = p["throat_downstream_arc_factor"] * rt
        self.Rb = p["chamber_blend_radius"]
        self.tc, self.te, self.rt, self.rc = tc, te, rt, rc
        # tangent point of the upstream throat arc and the converging cone
        self.x1 = -self.R1 * math.sin(tc)
        self.r1 = rt + self.R1 * (1 - math.cos(tc))
        # blend arc centre x (tangent to the chamber cylinder and to the cone)
        self.xb = (
            self.x1
            - self.Rb * math.sin(tc)
            + (self.r1 - rc + self.Rb * (1 - math.cos(tc))) / math.tan(tc)
        )
        self.xbc = self.xb + self.Rb * math.sin(tc)  # blend / cone tangent point
        # downstream arc / diverging cone tangent point
        self.x2 = self.R2 * math.sin(te)
        self.r2 = rt + self.R2 * (1 - math.cos(te))
        self.x_min = self.xb - p["chamber_length"]
        self.x_max = self.x2 + (p["exit_radius"] - self.r2) / math.tan(te)
        self.breakpoints = [self.x_min, self.xb, self.xbc, self.x1, 0.0, self.x2, self.x_max]

    def r(self, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=np.float64)
        out = np.empty_like(x)
        seg = np.searchsorted(np.asarray(self.breakpoints[1:-1]), x, side="right")
        # 0 cylinder, 1 blend arc, 2 converging cone, 3 upstream arc, 4 downstream arc, 5 cone
        out[seg == 0] = self.rc
        m = seg == 1
        out[m] = (self.rc - self.Rb) + np.sqrt(np.maximum(self.Rb**2 - (x[m] - self.xb) ** 2, 0))
        m = seg == 2
        out[m] = self.r1 - math.tan(self.tc) * (x[m] - self.x1)
        m = seg == 3
        out[m] = self.rt + self.R1 - np.sqrt(np.maximum(self.R1**2 - x[m] ** 2, 0))
        m = seg == 4
        out[m] = self.rt + self.R2 - np.sqrt(np.maximum(self.R2**2 - x[m] ** 2, 0))
        m = seg == 5
        out[m] = self.r2 + math.tan(self.te) * (x[m] - self.x2)
        return out


@dataclass
class Case:
    p: dict[str, Any]
    contour: Contour

    @property
    def x_channel_start(self) -> float:
        return self.contour.x_min + float(self.p["channels"]["start_offset"])

    @property
    def x_manifold(self) -> tuple[float, float]:
        m = self.p["manifold"]
        x1 = self.contour.x_max - float(m["end_gap"])
        return x1 - float(m["width"]), x1


def load_case(path: str | Path = CASE_JSON) -> Case:
    p = json.loads(Path(path).read_text(encoding="utf-8"))
    return Case(p=p, contour=Contour(p["contour"]))


def _layers(case: Case, x: np.ndarray) -> dict[str, np.ndarray]:
    ly = case.p["layers"]
    r_w = case.contour.r(x)
    r1 = r_w + ly["liner_thickness"]
    r2 = r1 + ly["channel_height"]
    return {"r_w": r_w, "r1": r1, "r2": r2, "r_out": r2 + ly["closeout_thickness"]}


def _phi(case: Case, r1: np.ndarray, r2: np.ndarray) -> np.ndarray:
    ch = case.p["channels"]
    count, land = int(ch["count"]), float(ch["land_width"])
    out: np.ndarray = 2 * math.pi / count - land / (0.5 * (r1 + r2))
    return out


def tables(case: Case, variant: Variant, n: int = 4001) -> dict[str, np.ndarray]:
    """Sampled tables over the full axial extent (uniform x plus all breakpoints)."""
    c = case.contour
    extra = [*c.breakpoints, case.x_channel_start, *case.x_manifold]
    x = np.unique(np.concatenate([np.linspace(c.x_min, c.x_max, n), extra]))
    t = _layers(case, x)
    t["x"] = x
    t["phi"] = _phi(case, t["r1"], t["r2"])
    if variant == "A":
        t["theta_c"] = np.zeros_like(x)
    else:
        beta = math.radians(case.p["channels"]["helix_angle_deg"])
        r_mid = 0.5 * (t["r1"] + t["r2"])
        ds = np.hypot(np.diff(x), np.diff(r_mid))
        dtheta = math.tan(beta) * ds / (0.5 * (r_mid[1:] + r_mid[:-1]))
        theta = np.concatenate([[0.0], np.cumsum(dtheta)])
        i0 = int(np.searchsorted(x, case.x_channel_start))
        t["theta_c"] = theta - theta[i0]  # theta_c = 0 where the channels start
    return t


def band_volume(x: np.ndarray, r_in: np.ndarray, r_out: np.ndarray) -> float:
    """Volume of an axisymmetric band: pi times the integral of (r_out^2 - r_in^2) dx."""
    return float(math.pi * np.trapezoid(r_out**2 - r_in**2, x))


def channel_volume(
    x: np.ndarray, r1: np.ndarray, r2: np.ndarray, phi: np.ndarray, *, count: int
) -> float:
    """Volume of N annular-sector channels: the integral of N phi/2 (r2^2 - r1^2) dx."""
    return float(np.trapezoid(count * phi / 2 * (r2**2 - r1**2), x))


def reference_volume(case: Case, variant: Variant, n: int = 400_001) -> float:
    """Solid volume in mm^3 by fine numerical integration of the analytic contour."""
    c = case.contour
    x = np.linspace(c.x_min, c.x_max, n)
    t = _layers(case, x)
    solid = band_volume(x, t["r_w"], t["r_out"])
    xm0, xm1 = case.x_manifold
    xc = np.linspace(case.x_channel_start, xm0, n)
    tc = _layers(case, xc)
    channels = channel_volume(
        xc,
        tc["r1"],
        tc["r2"],
        _phi(case, tc["r1"], tc["r2"]),
        count=int(case.p["channels"]["count"]),
    )
    xr = np.linspace(xm0, xm1, n // 10)
    tr = _layers(case, xr)
    ring = band_volume(xr, tr["r1"], tr["r2"])
    del variant  # the channel volume does not depend on theta_c (see module docstring)
    return solid - channels - ring


def reference_cavity_volume(case: Case, n: int = 400_001) -> float:
    """Volume of the internal cavity (channels + manifold ring) in mm^3."""
    c = case.contour
    x = np.linspace(c.x_min, c.x_max, n)
    t = _layers(case, x)
    return band_volume(x, t["r_w"], t["r_out"]) - reference_volume(case, "A", n)


def job(case: Case, variant: Variant, n: int = 4001) -> dict[str, Any]:
    """JSON-serializable job description for the PicoGK helper."""
    t = tables(case, variant, n)
    xm0, xm1 = case.x_manifold
    return {
        "variant": variant,
        "count": int(case.p["channels"]["count"]),
        "x_min": case.contour.x_min,
        "x_max": case.contour.x_max,
        "x_channel_start": case.x_channel_start,
        "x_channel_end": xm0 + float(case.p["channels"]["overlap_into_manifold"]),
        "x_manifold": [xm0, xm1],
        "tables": {k: v.tolist() for k, v in t.items()},
    }
