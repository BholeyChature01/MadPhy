"""CadQuery (OpenCASCADE B-rep) backend: builds a geometry job, exports STEP and STL.

Two inputs: a parts job (``{"mode": "parts"}``, see :mod:`madphy.geometry.parts`), whose
polygon profiles are revolved and united, minus its cuts (revolved rings, channel arrays as
ruled lofts of sector wires at the profile stations, one lofted and rotated N times, and
cylinders for holes); or a benchmark-section project file (below).

Run as a subprocess (``python -m madphy.geometry.cadquery_backend <job-or-project.json> <out_dir>``)
under the memory watchdog, mirroring the PicoGK helper: progress goes to stderr as
``stage:`` lines, results to ``<out_dir>/metrics.json``.

The body is a revolved spline profile between r_w(x) and r_out(x). Each channel is a loft
through annular-sector wires at ``loft_stations`` axial positions, rotated by theta_c(x) for
case B. The manifold is a revolved band. All cavities go in one multi-tool boolean cut.
Code copied from the ADR-0003 prototype (``prototypes/kernel_eval/cadquery_build.py``).
"""

from __future__ import annotations

import json
import math
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import numpy as np

from madphy.core.units import magnitude_in
from madphy.geometry.benchmark import Case, load_case, tables
from madphy.geometry.parts import ChannelArray, Hole, RevolvedPart, cut_from_json
from madphy.geometry.project import load_project

try:
    import cadquery as cq
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
except ImportError as exc:  # optional extra
    raise ImportError(
        "CadQuery is not installed. Install the geometry extra: uv sync --extra geometry"
    ) from exc

AXIS0, AXIS1 = cq.Vector(0, 0, 0), cq.Vector(1, 0, 0)


def _stage(name: str) -> None:
    print(f"stage: {name}", file=sys.stderr, flush=True)


def _pt(x: float, r: float, th: float) -> cq.Vector:
    return cq.Vector(x, r * math.cos(th), r * math.sin(th))


def _resample(t: dict[str, np.ndarray], x: np.ndarray) -> dict[str, np.ndarray]:
    return {k: np.interp(x, t["x"], v) for k, v in t.items()}


def _band(x: np.ndarray, r_in: np.ndarray, r_out: np.ndarray) -> cq.Solid:
    inner = cq.Edge.makeSpline([cq.Vector(a, b, 0) for a, b in zip(x, r_in, strict=True)])
    outer = cq.Edge.makeSpline(
        [cq.Vector(a, b, 0) for a, b in zip(x[::-1], r_out[::-1], strict=True)]
    )
    wire = cq.Wire.assembleEdges(
        [
            inner,
            cq.Edge.makeLine(cq.Vector(x[-1], r_in[-1], 0), cq.Vector(x[-1], r_out[-1], 0)),
            outer,
            cq.Edge.makeLine(cq.Vector(x[0], r_out[0], 0), cq.Vector(x[0], r_in[0], 0)),
        ]
    )
    return cq.Solid.revolve(wire, [], 360.0, AXIS0, AXIS1)


def _sector_wire(x: float, r1: float, r2: float, th0: float, th1: float) -> cq.Wire:
    tm = 0.5 * (th0 + th1)
    return cq.Wire.assembleEdges(
        [
            cq.Edge.makeThreePointArc(_pt(x, r1, th0), _pt(x, r1, tm), _pt(x, r1, th1)),
            cq.Edge.makeLine(_pt(x, r1, th1), _pt(x, r2, th1)),
            cq.Edge.makeThreePointArc(_pt(x, r2, th1), _pt(x, r2, tm), _pt(x, r2, th0)),
            cq.Edge.makeLine(_pt(x, r2, th0), _pt(x, r1, th0)),
        ]
    )


def adaptive_volume(shape: cq.Shape, eps: float = 1e-7) -> float:
    """Volume by OCC's adaptive integration; ``Shape.Volume()`` is off by up to -0.14 % here."""
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape.wrapped, props, eps)
    return float(props.Mass())


def build(case: Case, variant: str, stations: int, profile_points: int = 400) -> cq.Shape:
    t = tables(case, variant)  # type: ignore[arg-type]
    c = case.contour
    xb = np.linspace(c.x_min, c.x_max, profile_points)
    body = _band(xb, np.interp(xb, t["x"], t["r_w"]), np.interp(xb, t["x"], t["r_out"]))

    n = int(case.p["channels"]["count"])
    xm0, xm1 = case.x_manifold
    x_end = xm0 + float(case.p["channels"]["overlap_into_manifold"])
    xs = _resample(t, np.linspace(case.x_channel_start, x_end, stations))
    tools: list[cq.Shape] = []
    for k in range(n):
        wires = []
        for i in range(stations):
            centre = xs["theta_c"][i] + 2 * math.pi * k / n
            half = xs["phi"][i] / 2
            wires.append(
                _sector_wire(xs["x"][i], xs["r1"][i], xs["r2"][i], centre - half, centre + half)
            )
        tools.append(cq.Solid.makeLoft(wires, ruled=False))
    xr = np.linspace(xm0, xm1, 40)
    rr = _resample(t, xr)
    tools.append(_band(xr, rr["r1"], rr["r2"]))
    return body.cut(*tools)


def _profile(part: RevolvedPart) -> list[tuple[float, float]]:
    """Closed polygon: r_out forward, r_in back; runs of on-axis points reduced to their ends."""
    pts = [*zip(part.x, part.r_out, strict=True), *zip(part.x[::-1], part.r_in[::-1], strict=True)]
    pts = [(float(a), float(b)) for a, b in pts]
    pts = [p for i, p in enumerate(pts) if p != pts[i - 1]]  # drop repeats (closed ends)
    n = len(pts)
    return [p for i, p in enumerate(pts) if not (p[1] == 0 == pts[i - 1][1] == pts[(i + 1) % n][1])]


def _revolve(part: RevolvedPart) -> cq.Solid:
    wire = cq.Wire.makePolygon([cq.Vector(x, r, 0) for x, r in _profile(part)], close=True)
    return cq.Solid.revolve(wire, [], 360.0, AXIS0, AXIS1)


def _channels(c: ChannelArray) -> list[cq.Shape]:
    """One ruled loft through sector wires at the profile stations, rotated to all N places."""
    half = c.phi() / 2.0
    wires = [
        _sector_wire(float(x), float(a), float(b), c.theta0 - float(h), c.theta0 + float(h))
        for x, a, b, h in zip(c.x, c.r_in, c.r_out, half, strict=True)
    ]
    one = cq.Solid.makeLoft(wires, ruled=True)
    step = 360.0 / c.count
    return [one, *(one.rotate(AXIS0, AXIS1, k * step) for k in range(1, c.count))]


def _hole(h: Hole) -> cq.Solid:
    start, end = cq.Vector(*h.start), cq.Vector(*h.end)
    return cq.Solid.makeCylinder(h.diameter / 2.0, (end - start).Length, start, end - start)


# Tools per boolean cut (a resource setting, not geometry). Kerolox engine, 90 channels on this
# laptop: all 90 in one cut passed 14 GB within 10 s; batches of 10 took 213 s at 1.5 GB peak,
# batches of 30 took 292 s (Phase 6, 2026-12-08).
CUT_BATCH = 10


def build_parts(parts: list[RevolvedPart], cuts: list[Any] | None = None) -> cq.Shape:
    """Union of the revolved parts minus the cuts (disjoint parts stay separate solids)."""
    solids = [_revolve(p) for p in parts]
    body = solids[0].fuse(*solids[1:]) if len(solids) > 1 else solids[0]
    # One multi-tool cut per kind: OCC's multi-tool cut fails (invalid shape) when tools of
    # different kinds share faces, e.g. a channel floor on a manifold ring's inner cylinder.
    groups: dict[type, list[cq.Shape]] = {ChannelArray: [], RevolvedPart: [], Hole: []}
    for c in cuts or []:
        if isinstance(c, ChannelArray):
            groups[ChannelArray] += _channels(c)
        elif isinstance(c, Hole):
            groups[Hole].append(_hole(c))
        else:
            groups[RevolvedPart].append(_revolve(c))
    for tools in groups.values():
        for k in range(0, len(tools), CUT_BATCH):
            body = body.cut(*tools[k : k + CUT_BATCH])
    return body  # no clean(): merging faces after these cuts leaves an invalid shape


def _export(shape: cq.Shape, out: Path, tol: float, m: dict[str, Any]) -> None:
    m["is_valid"] = bool(shape.isValid())
    m["kernel_volume"] = adaptive_volume(shape)
    _stage("step")
    step = out / "part.step"
    shape.exportStep(str(step))
    m["step_path"] = str(step)
    _stage("stl")
    stl = out / "part.stl"
    shape.exportStl(str(stl), tolerance=tol, angularTolerance=0.1, relative=False)
    m["stl_path"] = str(stl)


def main(argv: list[str] | None = None) -> int:
    project_path, out_dir = (argv if argv is not None else sys.argv[1:])[:2]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    m: dict[str, Any] = {"kernel": "cadquery", "cadquery_version": cq.__version__}
    try:
        data = json.loads(Path(project_path).read_text(encoding="utf-8"))
        _stage("build")
        t0 = time.perf_counter()
        if data.get("mode") == "parts":
            shape = build_parts(
                [RevolvedPart.from_json(p) for p in data["parts"]],
                [cut_from_json(c) for c in data.get("cuts", [])],
            )
            tol = float(data["stl_tolerance_mm"])
        else:
            proj = load_project(project_path)
            g = proj.geometry
            m |= {"variant": proj.case, "loft_stations": g.loft_stations}
            shape = build(load_case(), proj.case, g.loft_stations)
            tol = magnitude_in(g.stl_tolerance, "mm")
        m["build_s"] = time.perf_counter() - t0
        _export(shape, out, tol, m)
        m["ok"] = True
    except Exception as exc:  # recorded in metrics.json, never hidden
        m["ok"] = False
        m["error"] = f"{type(exc).__name__}: {exc}"
        m["traceback"] = traceback.format_exc()
    (out / "metrics.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    return 0 if m["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
