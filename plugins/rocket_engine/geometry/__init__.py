"""Engine solids from the design card (Phase 3, T0 geometry, not structurally checked).

Every coordinate comes from a value on the card (spec input or computed), so each feature
traces back through provenance. Units: mm, x along the axis, x = 0 at the throat (bell) or at
the plug throat point B (aerospike).

Bell: one wall, revolved. Inner profile = chamber cylinder (r_c, L_cyl), straight convergent
cone to the throat (r_t), then the MOC divergent contour; sharp corners, open at both ends.
Outer profile r_out = r_in + t / cos(slope), i.e. normal thickness t on straight segments (the
slope is averaged at the two corners, so the thickness there is approximate).

Annular aerospike: the plug (solid of revolution under the contour, flat base at B, tip on
the axis, or a flat base at the cut when the spec truncates the plug) and a cowl ring of
thickness t and length L_cowl ending at the lip (r_lip, x_lip). The two parts are disjoint
(r_lip > r_B); supports and the subsonic feed passage are not designed.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from madphy.core.design import Design
from madphy.core.errors import GeometryError
from madphy.core.provenance import Value
from madphy.geometry.parts import RevolvedPart

__all__ = ["PROFILE_STEP_MM", "engine_parts"]

# Resampling step of the wall profile (a discretization setting, not physics): keeps the
# corner-averaged slope of the outer wall confined to one step next to each corner.
PROFILE_STEP_MM = 0.25


def _mm(design: Design, key: str) -> NDArray[np.float64] | float:
    v = design.card.get(key)
    if not isinstance(v, Value):
        raise GeometryError(f"cannot build geometry: {key!r} is not computed on the design card")
    m = v.quantity.m_as("mm")
    return np.asarray(m, dtype=np.float64) if np.ndim(m) else float(m)


def _f(design: Design, key: str) -> float:
    v = _mm(design, key)
    assert isinstance(v, float)
    return v


def _densify(x: NDArray[np.float64], r: NDArray[np.float64]) -> tuple[NDArray[np.float64], ...]:
    """Insert points so no segment is longer than ``PROFILE_STEP_MM`` (same polyline)."""
    xs, rs = [x[:1]], [r[:1]]
    for i in range(len(x) - 1):
        n = max(1, int(np.ceil(np.hypot(x[i + 1] - x[i], r[i + 1] - r[i]) / PROFILE_STEP_MM)))
        t = np.arange(1, n + 1) / n
        xs.append(x[i] + t * (x[i + 1] - x[i]))
        rs.append(r[i] + t * (r[i + 1] - r[i]))
    return np.concatenate(xs), np.concatenate(rs)


def _bell(d: Design) -> list[RevolvedPart]:
    lcyl, lconv = _f(d, "cylinder_length"), _f(d, "convergent_length")
    if lcyl <= 0:
        raise GeometryError(
            f"cannot build geometry: chamber cylinder length {lcyl:.3g} mm <= 0 "
            "(see check chamber_cylinder_positive)"
        )
    rc, rt, t = _f(d, "chamber_radius"), _f(d, "throat_radius"), _f(d, "wall_thickness")
    xn, rn = _mm(d, "nozzle_contour_x"), _mm(d, "nozzle_contour_r")
    assert isinstance(xn, np.ndarray) and isinstance(rn, np.ndarray)
    x = np.concatenate([[-(lcyl + lconv), -lconv, 0.0], xn[1:]])
    r = np.concatenate([[rc, rc, rt], rn[1:]])
    x, r = _densify(x, r)
    slope = np.gradient(r, x)
    return [RevolvedPart("thrust_chamber", x, r, r + t * np.sqrt(1.0 + slope**2))]


def _aerospike(d: Design) -> list[RevolvedPart]:
    cut = isinstance(d.card.get("truncated_contour_x"), Value)
    prefix = "truncated_contour" if cut else "nozzle_contour"
    xp, rp = _mm(d, f"{prefix}_x"), _mm(d, f"{prefix}_r")
    assert isinstance(xp, np.ndarray) and isinstance(rp, np.ndarray)
    x, r = _densify(xp, rp)
    plug = RevolvedPart("plug", x, np.zeros_like(r), r)
    r_lip, x_lip = _f(d, "exit_radius"), _f(d, "cowl_lip_x")
    t, length = _f(d, "wall_thickness"), _f(d, "cowl_length")
    xc = np.array([x_lip - length, x_lip])
    cowl = RevolvedPart("cowl", xc, np.full(2, r_lip), np.full(2, r_lip + t))
    return [plug, cowl]


def engine_parts(design: Design) -> list[RevolvedPart]:
    """The engine's solids for ``madphy.geometry.build.build_parts`` (the plugin's builder)."""
    nozzle = design.spec.nozzle  # type: ignore[attr-defined]
    builders = {"bell": _bell, "annular_aerospike": _aerospike}
    return builders[nozzle.type](design)
