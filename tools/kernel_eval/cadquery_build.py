"""Build the benchmark section with CadQuery (OpenCASCADE B-rep) and export STEP + STL.

The body is a revolved profile between r_w(x) and r_out(x), using splines through the shared
tables. Each channel is a loft through annular-sector wires at ``stations`` axial positions,
rotated by theta_c(x) for case B, which gives a helical loft. The manifold is a revolved band.
All cavities are removed with a single multi-tool boolean cut.

Usage: python cadquery_build.py --variant A --stations 48 --out DIR --stl-tol 0.05 0.01
"""

from __future__ import annotations

import argparse
import json
import math
import time
import traceback
from pathlib import Path
from typing import Any

import cadquery as cq
import numpy as np
from geometry_case import Case, load_case, tables
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from procmem import peak_working_set_mb

AXIS0, AXIS1 = cq.Vector(0, 0, 0), cq.Vector(1, 0, 0)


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
    """Volume by OCC's adaptive (error-controlled) integration.

    ``Shape.Volume()`` uses fixed-order Gauss integration. On the spline-revolved body of this
    case it is off by about -0.085%, while the adaptive form is within about 0.001%.
    """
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=["A", "B"], required=True)
    ap.add_argument("--stations", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--stl-tol", type=float, nargs="+", default=[0.05, 0.01])
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    m: dict[str, Any] = {
        "kernel": "cadquery",
        "cadquery_version": cq.__version__,
        "variant": args.variant,
        "stations": args.stations,
    }
    try:
        t0 = time.perf_counter()
        shape = build(load_case(), args.variant, args.stations)
        m["build_s"] = time.perf_counter() - t0
        m["is_valid"] = bool(shape.isValid())
        m["n_solids"] = len(shape.Solids())
        m["n_faces"] = len(shape.Faces())
        t0 = time.perf_counter()
        m["kernel_volume"] = adaptive_volume(shape)
        m["kernel_volume_s"] = time.perf_counter() - t0
        m["kernel_volume_default_gauss"] = float(shape.Volume())
        t0 = time.perf_counter()
        step = args.out / "part.step"
        shape.exportStep(str(step))
        m["step_export_s"] = time.perf_counter() - t0
        m["step_bytes"] = step.stat().st_size
        m["stl"] = []
        for tol in args.stl_tol:
            p = args.out / f"part_tol{tol:g}.stl"
            t0 = time.perf_counter()
            shape.exportStl(str(p), tolerance=tol, angularTolerance=0.1, relative=False)
            m["stl"].append(
                {
                    "tolerance": tol,
                    "path": str(p),
                    "export_s": time.perf_counter() - t0,
                    "bytes": p.stat().st_size,
                }
            )
        m["ok"] = True
    except Exception as exc:  # recorded, never hidden
        m["ok"] = False
        m["error"] = f"{type(exc).__name__}: {exc}"
        m["traceback"] = traceback.format_exc()
    m["peak_mem_mb"] = peak_working_set_mb()
    (args.out / "metrics.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in m.items() if k != "traceback"}))
    return 0 if m["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
