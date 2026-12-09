"""Phase 7: SU2 case for a bell design, and comparison of SU2's exit plane with the prediction.

Case (``export_case``): axisymmetric, inviscid (Euler), calorically perfect gas with the CEA
throat gamma (the gamma of the MOC contour), R = R_u / chamber molar mass, total conditions
p0 = chamber pressure and T0 = chamber temperature at the injector face, static back pressure =
design ambient pressure at the exit. The domain is the gas path from the injector face to the
nozzle exit (``layout.bell_wall``): no plume, no wall friction or heat transfer, frozen gas.

Prediction with the same gas model (``predictions.json``):

* mdot = m_r p0 A* / c*, c* from ``gasdyn.nozzle_ideal.characteristic_velocity_ideal`` (RP-1311
  eq. 6.11 with NACA 1135 eqs. 43-45) and m_r the Sauer start line's mass ratio (NACA TM 1147;
  1 for the corner's straight sonic line);
* uniform, parallel exit at the contour's M_e (the MOC design condition): T_e, p_e from NACA
  1135 eqs. (43)-(44), u_e = M_e sqrt(gamma R T_e);
* F = mdot u_e + (p_e - p_a) A_e (RP-1311 eq. 6.7), A_e = pi r_e^2 from the contour.

CFD side (``compare_case``): on SU2's outlet surface file, mdot = int rho u 2 pi r dr,
F = int (rho u^2 + p - p_a) 2 pi r dr (trapezoid rule on the nodes), mass-averaged Mach and the
largest flow angle. Numerical settings in the config (scheme, CFL, iterations) are starting
points, not physics; the grid resolution is the user's to converge.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from madphy import __version__
from madphy.core.constants import R_universal
from madphy.core.design import Design
from madphy.core.errors import MadPhyError
from madphy.core.provenance import Value
from madphy.core.units import Q_
from madphy.export.su2 import axis_wall_mesh, read_csv_columns, write_config, write_mesh
from rocket_engine.gasdyn.isentropic import pressure_ratio, temperature_ratio
from rocket_engine.gasdyn.nozzle_ideal import characteristic_velocity_ideal
from rocket_engine.geometry.layout import bell_wall

__all__ = ["CfdComparison", "compare_case", "export_case"]

FArr = NDArray[np.float64]

ASSUMPTIONS = (
    "axisymmetric, steady, inviscid (Euler): no wall friction or heat transfer",
    "calorically perfect gas: CEA throat gamma, R = R_u / chamber molar mass (frozen)",
    "total conditions p0 = chamber pressure, T0 = chamber temperature at the injector face, "
    "flow normal to the face",
    "domain ends at the nozzle exit plane: no plume; SU2 extrapolates a supersonic exit",
    "axis on y = 0 as a symmetry marker (SU2 axisymmetric convention, x along the axis)",
)
SOURCES = (
    "NASA RP-1311 Part I (Gordon & McBride 1994) eqs. (6.7), (6.11)",
    "NACA Report 1135 (Ames Research Staff 1953) eqs. (43)-(45)",
    "NACA TM 1147 (Sauer 1947): start-line mass ratio, rounded throats",
    "SU2 v8.6.0 config_template.cfg and Mesh File documentation (su2code.github.io)",
)
_COMPARED = ("mass_flow", "thrust", "exit_mach")


def _q(d: Design, key: str, unit: str) -> float:
    v = d.card.get(key)
    if not isinstance(v, Value):
        raise MadPhyError(f"CFD export: {key!r} is not computed on the design card")
    return float(v.quantity.m_as(unit))


def _stations(x: FArr, r: FArr, keys: FArr, n_axial: int) -> tuple[FArr, FArr]:
    """About ``n_axial`` cells evenly spaced in arc length, plus the exact ``keys`` stations."""
    s = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(x), np.diff(r)))])
    xs = np.interp(np.linspace(0.0, s[-1], n_axial + 1), s, x)
    near = np.min(np.abs(xs[:, None] - keys[None, :]), axis=1) < 0.3 * s[-1] / n_axial
    xs = np.unique(np.concatenate([xs[~near], keys]))
    return xs, np.interp(xs, x, r)


def _predictions(d: Design) -> dict[str, Any]:
    gamma = _q(d, "throat_gamma", "")
    molar = _q(d, "chamber_molar_mass", "kg/mol")
    t0, p0 = _q(d, "chamber_temperature", "K"), _q(d, "chamber_pressure", "Pa")
    pa = _q(d, "ambient_pressure", "Pa")
    me = _q(d, "contour_exit_mach", "")
    ratio_v = d.card.get("nozzle_start_line_mass_ratio")
    ratio = float(ratio_v.quantity.m_as("")) if isinstance(ratio_v, Value) else 1.0
    rgas = float((R_universal / Q_(molar, "kg/mol")).m_as("J/(kg*K)"))
    cstar = characteristic_velocity_ideal(Q_(gamma, ""), Q_(molar, "kg/mol"), Q_(t0, "K")).m_as(
        "m/s"
    )
    at, re = _q(d, "throat_area", "m**2"), _q(d, "exit_radius", "m")
    mdot = ratio * p0 * at / cstar
    te = t0 * float(temperature_ratio(Q_(me, ""), Q_(gamma, "")).m)
    pe = p0 * float(pressure_ratio(Q_(me, ""), Q_(gamma, "")).m)
    ue = me * math.sqrt(gamma * rgas * te)
    ae = math.pi * re**2
    return {
        "gas": {
            "gamma": gamma,
            "gas_constant": rgas,
            "total_pressure": p0,
            "total_temperature": t0,
            "back_pressure": pa,
        },
        "predicted": {
            "start_line_mass_ratio": ratio,
            "mass_flow": mdot,
            "thrust": mdot * ue + (pe - pa) * ae,
            "exit_mach": me,
            "exit_pressure": pe,
            "exit_flow_angle_max": 0.0,
        },
        "units": {
            "mass_flow": "kg/s",
            "thrust": "N",
            "exit_pressure": "Pa",
            "exit_flow_angle_max": "deg",
            "geometry": "m",
        },
    }


def _config(pred: dict[str, Any], iterations: int) -> dict[str, str]:
    g = pred["gas"]
    p0, t0 = f"{g['total_pressure']:.10g}", f"{g['total_temperature']:.10g}"
    return {
        "SOLVER": "EULER",
        "MATH_PROBLEM": "DIRECT",
        "AXISYMMETRIC": "YES",
        "FLUID_MODEL": "IDEAL_GAS",
        "GAMMA_VALUE": f"{g['gamma']:.10g}",
        "GAS_CONSTANT": f"{g['gas_constant']:.10g}",
        "REF_DIMENSIONALIZATION": "DIMENSIONAL",
        "FREESTREAM_OPTION": "TEMPERATURE_FS",
        "FREESTREAM_PRESSURE": p0,
        "FREESTREAM_TEMPERATURE": t0,
        "MACH_NUMBER": "1E-9",
        "INIT_OPTION": "TD_CONDITIONS",
        "MARKER_EULER": "( wall )",
        "MARKER_SYM": "( axis )",
        "INLET_TYPE": "TOTAL_CONDITIONS",
        "MARKER_INLET": f"( inlet, {t0}, {p0}, 1.0, 0.0, 0.0 )",
        "MARKER_OUTLET": f"( outlet, {g['back_pressure']:.10g} )",
        "MARKER_PLOTTING": "( outlet )",
        "MARKER_MONITORING": "( wall )",
        "MARKER_ANALYZE": "( inlet, outlet )",
        "MARKER_ANALYZE_AVERAGE": "MASSFLUX",
        "CONV_NUM_METHOD_FLOW": "ROE",
        "MUSCL_FLOW": "YES",
        "SLOPE_LIMITER_FLOW": "VENKATAKRISHNAN",
        "TIME_DISCRE_FLOW": "EULER_IMPLICIT",
        "CFL_NUMBER": "5.0",
        "CFL_ADAPT": "YES",
        "CFL_ADAPT_PARAM": "( 0.5, 1.5, 1.0, 100.0 )",
        "ITER": str(iterations),
        "CONV_FIELD": "RMS_DENSITY",
        "CONV_RESIDUAL_MINVAL": "-10",
        "MESH_FILENAME": "nozzle.su2",
        "MESH_FORMAT": "SU2",
        "OUTPUT_FILES": "( RESTART, PARAVIEW, SURFACE_CSV )",
        "VOLUME_OUTPUT": "( COORDINATES, SOLUTION, PRIMITIVE )",
        "TABULAR_FORMAT": "CSV",
        "SURFACE_FILENAME": "surface_flow",
        "CONV_FILENAME": "history",
    }


def export_case(
    design: Design,
    out_dir: Path,
    *,
    n_axial: int = 400,
    n_radial: int = 60,
    iterations: int = 20000,
    source: str = "",
) -> Path:
    """Write the SU2 case of a bell design into ``out_dir`` (created; must not exist)."""
    nozzle_type = getattr(getattr(design.spec, "nozzle", None), "type", None)
    if nozzle_type != "bell":
        raise MadPhyError(f"CFD export supports the bell nozzle only (nozzle type {nozzle_type!r})")
    if n_axial < 10 or n_radial < 2:
        raise MadPhyError(f"mesh too coarse: n_axial {n_axial} (>= 10), n_radial {n_radial} (>= 2)")
    xw, rw, _ = bell_wall(design)
    lconv, xe = _q(design, "convergent_length", "mm"), float(xw[-1])
    xs, rs = _stations(xw, rw, np.array([xw[0], -lconv, 0.0, xe]), n_axial)
    mesh = axis_wall_mesh(xs / 1e3, rs / 1e3, n_radial=n_radial)
    pred = _predictions(design)
    pred |= {
        "plugin": design.plugin,
        "source_run": source,
        "madphy_version": __version__,
        "geometry": {
            "inlet_x": float(xw[0]) / 1e3,
            "throat_radius": _q(design, "throat_radius", "m"),
            "exit_x": xe / 1e3,
            "exit_radius": float(rw[-1]) / 1e3,
        },
        "mesh": {"stations": len(xs), "n_radial": n_radial, "cells": len(mesh.quads)},
        "assumptions": list(ASSUMPTIONS),
        "sources": list(SOURCES),
    }
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=False)
    write_mesh(mesh, out / "nozzle.su2")
    write_config(
        _config(pred, iterations),
        out / "nozzle.cfg",
        header=f"MadPhy {__version__} SU2 case for design {source or design.plugin}\n"
        "Euler, axisymmetric, perfect gas; numerical settings are starting points",
    )
    (out / "predictions.json").write_text(json.dumps(pred, indent=2) + "\n", encoding="utf-8")
    (out / "README.md").write_text(_readme(pred), encoding="utf-8")
    return out


def _readme(pred: dict[str, Any]) -> str:
    p = pred["predicted"]
    return "\n".join(
        [
            "# SU2 case (MadPhy Phase 7)",
            "",
            f"From design run `{pred['source_run'] or 'n/a'}`, MadPhy {pred['madphy_version']}.",
            "",
            "Run SU2 (v8, not bundled with MadPhy) in this folder, then compare:",
            "",
            "```",
            "SU2_CFD nozzle.cfg",
            "madphy cfd compare . surface_flow.csv [--tolerance <percent>]",
            "```",
            "",
            "Check that the residuals in `history.csv` have dropped and leveled off before "
            "comparing, and repeat at a finer mesh (`--axial`, `--radial`) to see the grid error.",
            "",
            "## Prediction (same gas model)",
            "",
            f"- mass flow {p['mass_flow']:.6g} kg/s (start-line mass ratio "
            f"{p['start_line_mass_ratio']:.4f})",
            f"- thrust {p['thrust']:.6g} N at back pressure {pred['gas']['back_pressure']:.6g} Pa",
            f"- uniform exit Mach {p['exit_mach']:.5g}, parallel flow",
            "",
            "## Assumptions",
            "",
            *[f"- {a}" for a in pred["assumptions"]],
            "",
            "## Sources",
            "",
            *[f"- {s}" for s in pred["sources"]],
            "",
            "Design aid only, not a validation: T0 unless test data say otherwise.",
            "",
        ]
    )


@dataclass(frozen=True)
class CfdComparison:
    """CFD exit plane against the prediction; ``passed`` is None when no tolerance is given."""

    rows: dict[str, dict[str, Any]]
    tolerance_pct: float | None
    passed: bool | None


def compare_case(
    case_dir: Path, surface_csv: Path, *, tolerance_pct: float | None = None
) -> CfdComparison:
    """Compare SU2's outlet surface file with ``predictions.json``; write comparison files."""
    case = Path(case_dir)
    pfile = case / "predictions.json"
    if not pfile.is_file():
        raise MadPhyError(f"{case} is not a MadPhy CFD case (missing predictions.json)")
    pred = json.loads(pfile.read_text(encoding="utf-8"))
    cols = read_csv_columns(
        Path(surface_csv), ["x", "y", "Density", "Momentum_x", "Momentum_y", "Pressure"]
    )
    geo, gas = pred["geometry"], pred["gas"]
    re, xe = geo["exit_radius"], geo["exit_x"]
    if np.any(np.abs(cols["x"] - xe) > 1e-4 * re):
        raise MadPhyError(
            f"{surface_csv}: points off the exit plane x = {xe:.6g} m; give the surface file "
            "of the outlet marker (MARKER_PLOTTING= ( outlet ))"
        )
    order = np.argsort(cols["y"])
    y, rho = cols["y"][order], cols["Density"][order]
    mx, my, p = cols["Momentum_x"][order], cols["Momentum_y"][order], cols["Pressure"][order]
    if y[0] > 1e-3 * re or y[-1] < (1 - 1e-3) * re:
        raise MadPhyError(
            f"{surface_csv}: outlet points cover y {y[0]:.4g} to {y[-1]:.4g} m, not 0 to "
            f"{re:.4g} m (the exit plane)"
        )

    def integral(f: FArr) -> float:
        g = f * 2.0 * math.pi * y
        return float(np.sum(0.5 * (g[1:] + g[:-1]) * np.diff(y)))

    mach = np.hypot(mx, my) / rho / np.sqrt(gas["gamma"] * p / rho)
    mdot = integral(mx)
    cfd = {
        "mass_flow": mdot,
        "thrust": integral(mx * mx / rho + p - gas["back_pressure"]),
        "exit_mach": integral(mach * mx) / mdot,
        "exit_flow_angle_max": float(np.degrees(np.max(np.abs(np.arctan2(my, mx))))),
    }
    rows: dict[str, dict[str, Any]] = {}
    for key, value in cfd.items():
        want = pred["predicted"][key]
        err = 100.0 * (value / want - 1.0) if key in _COMPARED else None
        rows[key] = {
            "cfd": value,
            "predicted": want,
            "unit": pred["units"].get(key, ""),
            "error_pct": err,
        }
    passed = (
        None
        if tolerance_pct is None
        else all(abs(rows[k]["error_pct"]) <= tolerance_pct for k in _COMPARED)
    )
    res = CfdComparison(rows, tolerance_pct, passed)
    _write_comparison(case, Path(surface_csv), res)
    return res


def _write_comparison(case: Path, surface_csv: Path, res: CfdComparison) -> None:
    payload = {
        "surface_file": str(surface_csv),
        "tolerance_pct": res.tolerance_pct,
        "passed": res.passed,
        "rows": res.rows,
    }
    (case / "comparison.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    verdict = (
        "no tolerance stated: errors reported only"
        if res.passed is None
        else f"{'PASS' if res.passed else 'FAIL'} at tolerance {res.tolerance_pct:g} %"
    )
    lines = [
        "# CFD vs prediction (exit plane)",
        "",
        f"Surface file: `{surface_csv}`. {verdict}.",
        "",
        "| quantity | CFD | predicted | unit | error % |",
        "|---|---|---|---|---|",
    ]
    for k, r in res.rows.items():
        err = "n/a" if r["error_pct"] is None else f"{r['error_pct']:+.3f}"
        lines.append(f"| {k} | {r['cfd']:.6g} | {r['predicted']:.6g} | {r['unit']} | {err} |")
    lines += ["", "Integrals use the trapezoid rule on the outlet nodes.", ""]
    (case / "comparison.md").write_text("\n".join(lines), encoding="utf-8")
