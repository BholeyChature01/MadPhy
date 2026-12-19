"""Chamber and nozzle contour checks."""

from __future__ import annotations

import math

import numpy as np

from madphy.core.design import Design
from madphy.core.provenance import Value
from madphy.core.verification import (
    Outcome,
)
from rocket_engine.nozzle.bell import SAUER_COMPARED_MIN_RATIO

CONTOUR_AREA_TOLERANCE = 0.005


PLUG_TANGENCY_TOLERANCE_DEG = 0.5


def contour_valid(design: Design) -> Outcome:
    xs, rs = design.card.get("nozzle_contour_x"), design.card.get("nozzle_contour_r")
    if not isinstance(xs, Value) or not isinstance(rs, Value):
        return Outcome(passed=None, message="nozzle contour not computed")
    x, r = xs.quantity.m_as("m"), rs.quantity.m_as("m")
    problems = []
    if len(x) != len(r) or len(x) < 3:
        problems.append(f"{len(x)} x vs {len(r)} r points")
    else:
        if not np.all(np.diff(x) > 0):
            problems.append("x not strictly increasing")
        if not (r[0] > 0 and np.all(r >= 0)):
            problems.append("radius negative (or zero at the throat)")
    return Outcome(
        passed=not problems,
        message="; ".join(problems) or f"{len(x)} points, x increasing, r >= 0",
    )


def plug_streamline(design: Design) -> Outcome:
    err = design.card.get("plug_tangency_error")
    if not isinstance(err, Value):
        return Outcome(passed=None, message="not an aerospike design")
    deg = float(err.quantity.m_as("degree"))
    return Outcome(
        passed=deg <= PLUG_TANGENCY_TOLERANCE_DEG,
        message=(
            f"plug wall vs local flow direction: max {deg:.3f} deg over interior segments "
            f"(tolerance {PLUG_TANGENCY_TOLERANCE_DEG} deg)"
        ),
        margin=PLUG_TANGENCY_TOLERANCE_DEG - deg,
    )


def cylinder_positive(design: Design) -> Outcome:
    lcyl = design.card.get("cylinder_length")
    if not isinstance(lcyl, Value):
        return Outcome(passed=None, message="no chamber on this design")
    mm = float(lcyl.quantity.m_as("mm"))
    return Outcome(
        passed=mm > 0.0,
        message=(
            f"chamber cylinder length {mm:.3g} mm"
            + (
                ""
                if mm > 0.0
                else ": the convergent alone exceeds L* A_t; raise L* or lower "
                "the contraction ratio, or steepen the convergent"
            )
        ),
        measured=lcyl.quantity,
    )


def sauer_range(design: Design) -> Outcome:
    if "nozzle_start_line_mass_ratio" not in design.card:
        return Outcome(passed=None, message="sharp-corner contour: no transonic start line")
    ratio = design.card.get("throat_curvature_ratio")
    if not isinstance(ratio, Value):
        return Outcome(passed=None, message="throat curvature ratio not computed")
    r = float(ratio.quantity.m_as(""))
    return Outcome(
        passed=r >= SAUER_COMPARED_MIN_RATIO,
        message=(
            f"throat curvature ratio {r:g}; NACA TM 1147 compared Sauer's start line with "
            f"exact nozzle flows only down to {SAUER_COMPARED_MIN_RATIO:.3g} (round alpha 0.50 "
            "vs 0.42 there): below it the throat region is low confidence"
        ),
        margin=r - SAUER_COMPARED_MIN_RATIO,
    )


def contour_area(design: Design) -> Outcome:
    re, ae = design.card.get("exit_radius"), design.card.get("exit_area")
    if not isinstance(re, Value) or not isinstance(ae, Value):
        return Outcome(passed=None, message="exit radius or exit area not computed")
    dev = float((math.pi * re.quantity**2 / ae.quantity).to("").magnitude) - 1.0
    return Outcome(
        passed=abs(dev) <= CONTOUR_AREA_TOLERANCE,
        message=(
            f"contour exit area pi r_e^2 vs sized exit area: deviation {dev:+.3%} "
            f"(tolerance {CONTOUR_AREA_TOLERANCE:.1%})"
        ),
        margin=CONTOUR_AREA_TOLERANCE - abs(dev),
    )
