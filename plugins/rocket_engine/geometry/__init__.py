"""Engine solids from the design card (Phase 3, T0 geometry, not structurally checked).

Every coordinate comes from a value on the card (spec input or computed), so each feature
traces back through provenance. Units: mm, x along the axis, x = 0 at the throat (bell) or at
the plug throat point B (aerospike).

Bell with an ``assembly`` section: the whole featured engine (``layout.Layout.solids``).

Bell without: one wall, revolved. Inner profile = chamber cylinder (r_c, L_cyl), straight convergent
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

from madphy.core.design import Design
from madphy.core.provenance import Value
from madphy.geometry.parts import RevolvedPart, Solids
from rocket_engine.geometry.layout import (
    PROFILE_STEP_MM,
    _densify,
    _f,
    _mm,
    bell_wall,
    has_assembly,
    layout,
)

__all__ = ["PROFILE_STEP_MM", "engine_parts"]


def _bell(d: Design) -> list[RevolvedPart] | Solids:
    if has_assembly(d):
        return layout(d).solids
    x, r, sec = bell_wall(d)
    return [RevolvedPart("thrust_chamber", x, r, r + _f(d, "wall_thickness") * sec)]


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


def engine_parts(design: Design) -> list[RevolvedPart] | Solids:
    """The engine's solids for ``madphy.geometry.build.build_parts`` (the plugin's builder)."""
    nozzle = design.spec.nozzle  # type: ignore[attr-defined]
    builders = {"bell": _bell, "annular_aerospike": _aerospike}
    return builders[nozzle.type](design)
