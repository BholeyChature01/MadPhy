"""Bell wall profile and the Phase 6 engine layout (positions, clearances, solids).

Everything is read from the design card (spec inputs and computed values), so every feature
traces back through provenance. Units: mm and rad; x along the axis, x = 0 at the throat, the
injector face at x_f = -(L_cyl + L_conv), the nozzle exit at x_e. Angles from +y towards +z.

Layout, from the card (no new physics, plain geometry):

* Wall: the Phase 3 bell wall, normal thickness t. Cooling channels sit normal to the gas-side
  wall: floor r_w + t_l sec, top r_w + (t_l + h) sec (sec = sqrt(1 + slope^2)); N channels,
  ribs ``rib_width`` wide at the floor, as in the cooling march (whose width uses the radial
  offset r + t_l; the two agree on the cylinder).
* Coolant rings: outlet next to the injector face, inlet at the nozzle exit, each set in from
  the end by the closeout t_o = t - t_l - h; a ring spans the channel floor to ``height`` above
  the channel tops, the channels end half-way into each ring, and the wall is raised over the
  ring by ``height`` (boss, closeout t_o kept, 45-degree ramp on its open side). One radial
  port per ring at theta = pi.
* Injector body (one print with the wall, touching it at the face plane x_f): from the face,
  plate, fuel groove (centred on the element ring), separating wall, oxidizer dome (on the
  axis), back wall. Element k at theta_k = 2 pi k / N_e: fuel hole axial from the face into
  the groove; two oxidizer holes in the element's meridional plane, leaving the face at
  r_e +/- s with s = L_imp tan(alpha) so their axes meet the fuel jet L_imp downstream, running
  back into the dome. Fuel port radial into the groove at theta = pi / N_e; oxidizer port on
  the axis into the dome; chamber-pressure tap axial from the face at ``radius`` to the groove
  depth, then radial out, at theta = 3 pi / N_e.
* Flange (optional): a ring on the back of the body, bolt holes on a circle at
  theta = pi / N_b + 2 pi j / N_b.

Cut tools reach ``EXTEND_MM`` past the surface they open through, so every opening breaks
through cleanly (a discretization setting, not a design dimension).

Clearances are the solid left between neighbouring features (mm); every one must be >= 0 for
the parts to fit (check ``assembly_features_fit``) and, with the feature sizes, at least the
AM minimum feature (Phase 6 manufacturing checks).
"""

from __future__ import annotations

import math
from functools import cached_property

import numpy as np
from numpy.typing import NDArray

from madphy.core.design import Design
from madphy.core.errors import GeometryError
from madphy.core.provenance import Value
from madphy.core.units import Q_
from madphy.geometry.parts import ChannelArray, Cut, Hole, RevolvedPart, Solids
from madphy.manufacturing import OUTSIDE, Features
from rocket_engine.spec import RocketEngineSpec

__all__ = [
    "CHORD_TOLERANCE_MM",
    "EXTEND_MM",
    "PROFILE_STEP_MM",
    "Layout",
    "bell_wall",
    "design_assembly",
    "has_assembly",
    "layout",
]

# Discretization settings, not physics.
PROFILE_STEP_MM = 0.25  # wall resampling: keeps the corner-averaged slope to one step
# Featured-engine stations: the fewest wall points whose chords stay within this of the 0.25 mm
# wall polyline (inner and outer); straight runs keep only their ends. Same as the STL tolerance.
CHORD_TOLERANCE_MM = 0.01
EXTEND_MM = 1.0  # cut tools reach this far past the surface they open through

FArr = NDArray[np.float64]


def _mm(design: Design, key: str) -> FArr | float:
    v = design.card.get(key)
    if not isinstance(v, Value):
        raise GeometryError(f"cannot build geometry: {key!r} is not computed on the design card")
    m = v.quantity.m_as("mm")
    return np.asarray(m, dtype=np.float64) if np.ndim(m) else float(m)


def _f(design: Design, key: str) -> float:
    v = _mm(design, key)
    assert isinstance(v, float)
    return v


def _densify(x: FArr, r: FArr) -> tuple[FArr, FArr]:
    """Insert points so no segment is longer than ``PROFILE_STEP_MM`` (same polyline)."""
    xs, rs = [x[:1]], [r[:1]]
    for i in range(len(x) - 1):
        n = max(1, int(np.ceil(np.hypot(x[i + 1] - x[i], r[i + 1] - r[i]) / PROFILE_STEP_MM)))
        t = np.arange(1, n + 1) / n
        xs.append(x[i] + t * (x[i + 1] - x[i]))
        rs.append(r[i] + t * (r[i + 1] - r[i]))
    return np.concatenate(xs), np.concatenate(rs)


VARYING_STATIONS = "varying cooling stations are not built yet"
"""Message prefix when the layout refuses a station table that varies (a failing check)."""


def bell_wall(d: Design) -> tuple[FArr, FArr, FArr]:
    """Gas-side wall (x, r) resampled at ``PROFILE_STEP_MM`` and sec = sqrt(1 + slope^2)."""
    lcyl, lconv = _f(d, "cylinder_length"), _f(d, "convergent_length")
    if lcyl <= 0:
        raise GeometryError(
            f"cannot build geometry: chamber cylinder length {lcyl:.3g} mm <= 0 "
            "(see check chamber_cylinder_positive)"
        )
    rc, rt = _f(d, "chamber_radius"), _f(d, "throat_radius")
    xn, rn = _mm(d, "nozzle_contour_x"), _mm(d, "nozzle_contour_r")
    assert isinstance(xn, np.ndarray) and isinstance(rn, np.ndarray)
    x, r = _densify(
        np.concatenate([[-(lcyl + lconv), -lconv, 0.0], xn[1:]]),
        np.concatenate([[rc, rc, rt], rn[1:]]),
    )
    return x, r, np.sqrt(1.0 + np.gradient(r, x) ** 2)


_GROUPS = ("coolant_manifold", "injector", "chamber_pressure_port", "flange")


def design_assembly(d: Design, spec: RocketEngineSpec) -> None:
    """Put the assembly inputs on the card as ``assembly_<group>_<field>`` spec inputs."""
    a = spec.assembly
    if a is None:
        d.not_computed("assembly", "no assembly section in the spec (Phase 6 engine features)")
        return
    for group in _GROUPS:
        section = getattr(a, group)
        if section is None:
            continue
        for name in type(section).model_fields:
            raw = getattr(section, name)
            key = f"assembly_{group}_{name}"
            d.put(key, d.graph.spec_input(key, raw if hasattr(raw, "units") else Q_(raw, "")))


def has_assembly(d: Design) -> bool:
    return isinstance(d.card.get("assembly_injector_face_thickness"), Value)


def _pt(x: float, r: float, th: float) -> tuple[float, float, float]:
    return (float(x), float(r * math.cos(th)), float(r * math.sin(th)))


class Layout:
    """Positions, clearances and feature sizes of the assembled engine (see module docstring)."""

    def __init__(self, d: Design) -> None:
        def a(group: str, name: str) -> float:
            return _f(d, f"assembly_{group}_{name}")

        def n(key: str) -> int:
            v = d.card.get(key)
            if not isinstance(v, Value):
                raise GeometryError(f"cannot lay out the engine: {key!r} is not computed")
            return round(float(v.quantity.m_as("")))

        # shortcut: geometry builds constant channels only; add tapered and bifurcated channel
        # arrays when a varying-station design must be printed
        for key in ("channel_station_count", "channel_station_height",
                    "channel_station_rib_width", "channel_station_liner_thickness"):  # fmt: skip
            col = d.card.get(key)
            if isinstance(col, Value) and np.ptp(np.atleast_1d(col.quantity.m)) > 0:
                raise GeometryError(
                    f"{VARYING_STATIONS} (geometry uses constant channels; {key} varies)"
                )
        self.xw, self.rw, self.sec = bell_wall(d)
        xf, xe = float(self.xw[0]), float(self.xw[-1])
        rc = _f(d, "chamber_radius")
        t, tl, h = _f(d, "wall_thickness"), _f(d, "liner_thickness"), _f(d, "channel_height")
        to = t - tl - h
        self.n_ch, self.rib = n("channel_count"), _f(d, "rib_width")
        mh, ml = a("coolant_manifold", "height"), a("coolant_manifold", "length")
        self.t, self.tl, self.h, self.to, self.mh = t, tl, h, to, mh
        # coolant rings (cavity x ranges): outlet at the injector end, inlet at the exit
        self.rings = {"outlet": (xf + to, xf + to + ml), "inlet": (xe - to - ml, xe - to)}
        self.d_cp = a("coolant_manifold", "port_diameter")

        # injector
        g = "injector"
        face, gh, sep = (
            a(g, "face_thickness"),
            a(g, "fuel_manifold_height"),
            a(g, "manifold_separation"),
        )
        dh, back = a(g, "oxidizer_dome_height"), a(g, "back_wall_thickness")
        self.re, self.wg = a(g, "element_ring_radius"), a(g, "fuel_manifold_width")
        self.rd = a(g, "oxidizer_dome_radius")
        v = d.card[f"assembly_{g}_impingement_half_angle"]
        assert isinstance(v, Value)
        self.alpha = float(v.quantity.m_as("rad"))
        self.s = a(g, "impingement_distance") * math.tan(self.alpha)
        self.ne = n("injector_element_count")
        self.df, self.do = _f(d, "fuel_hole_diameter"), _f(d, "oxidizer_hole_diameter")
        self.d_fp, self.d_op = a(g, "fuel_port_diameter"), a(g, "oxidizer_port_diameter")
        self.xf, self.xe = xf, xe
        self.xb = xf - (face + gh + sep + dh + back)
        self.groove = (xf - face - gh, xf - face)
        self.dome = (self.xb + back, self.xb + back + dh)
        self.face = face
        self.rb = float(self.outer_r(np.array([xf]))[0])  # body radius = wall outer at the face
        self.d_pc, self.r_pc = (
            a("chamber_pressure_port", "diameter"),
            a("chamber_pressure_port", "radius"),
        )
        self.flange = None
        if isinstance(d.card.get("assembly_flange_thickness"), Value):
            fl = "flange"
            self.flange = (
                a(fl, "outer_radius"),
                a(fl, "thickness"),
                n("assembly_flange_bolt_count"),
                a(fl, "bolt_circle_radius"),
                a(fl, "bolt_hole_diameter"),
            )
        self.rc = rc

    # -- profiles ------------------------------------------------------------------------------

    def _boss_weight(self, x: FArr) -> FArr:
        w = np.zeros_like(x)
        for x0, x1 in self.rings.values():
            out = np.maximum(np.maximum(x0 - self.to - x, x - (x1 + self.to)), 0.0)
            w = np.maximum(w, np.clip(1.0 - out / self.mh, 0.0, 1.0))
        return w

    def outer_r(self, x: FArr) -> FArr:
        """Wall outer radius: normal thickness t, raised by the ring height over each ring."""
        rw, sec = np.interp(x, self.xw, self.rw), np.interp(x, self.xw, self.sec)
        return np.asarray(rw + (self.t + self.mh * self._boss_weight(x)) * sec)

    def _offset(self, x: FArr, depth: float) -> FArr:
        return np.asarray(np.interp(x, self.xw, self.rw) + depth * np.interp(x, self.xw, self.sec))

    def _oxidizer_r(self, x: float, sign: int) -> float:
        """Axis radius of the outer (+1) or inner (-1) oxidizer hole at x."""
        return self.re + sign * (self.s + (self.xf - x) * math.tan(self.alpha))

    # -- checks --------------------------------------------------------------------------------

    @cached_property
    def clearances(self) -> dict[str, float]:
        """Solid left between neighbouring features, mm (>= 0 to fit)."""
        ta, ca = math.tan(self.alpha), math.cos(self.alpha)
        ne, s, re = self.ne, self.s, self.re
        xg = 0.5 * sum(self.groove)
        xd = 0.5 * sum(self.dome)
        ro_g = self._oxidizer_r(xg, +1)
        c = {
            "closeout over the channels": self.to,
            "coolant port inside its ring (axial)": min(x1 - x0 for x0, x1 in self.rings.values())
            - self.d_cp,
            "fuel and oxidizer holes at the face": s - (self.df + self.do) / 2,
            "adjacent injector elements": min(
                2 * re * math.sin(math.pi / ne) - self.df,
                2 * (re - s) * math.sin(math.pi / ne) - self.do,
                2 * (re + s) * math.sin(math.pi / ne) - self.do,
            ),
            "fuel hole inside the fuel manifold": (self.wg - self.df) / 2,
            "oxidizer hole to fuel manifold": (s + self.face * ta - self.wg / 2) * ca - self.do / 2,
            "outer oxidizer hole inside the chamber at the face": self.rc - (re + s + self.do / 2),
            "inner oxidizer hole off the axis": self._oxidizer_r(xd, -1) - self.do / 2,
            "oxidizer holes inside the dome": self.rd - (self._oxidizer_r(xd, +1) + self.do / 2),
            "oxidizer dome inside the body": self.rb - self.rd,
            "oxidizer port inside the dome": self.rd - self.d_op / 2,
            "fuel port inside the fuel manifold (axial)": (self.groove[1] - self.groove[0])
            - self.d_fp,
            "fuel port to oxidizer holes": ro_g * math.sin(math.pi / ne)
            - (self.d_fp + self.do) / 2,
            "pressure port inside the chamber at the face": self.rc - self.r_pc - self.d_pc / 2,
            "pressure port to fuel manifold": self.r_pc - self.d_pc / 2 - (re + self.wg / 2),
            "pressure port to oxidizer holes": min(
                self._ray_distance(self._oxidizer_r(x, +1), self.r_pc, math.pi / ne)
                for x in (self.xf, xg)
            )
            - (self.d_pc + self.do) / 2,
            "pressure port to fuel port": self.r_pc * math.sin(2 * math.pi / ne)
            - (self.d_pc + self.d_fp) / 2,
        }
        if self.flange:
            rf, _tf, nb, rbc, db = self.flange
            c |= {
                "bolt holes clear of the body": rbc - db / 2 - self.rb,
                "bolt holes inside the flange": rf - rbc - db / 2,
                "adjacent bolt holes": 2 * rbc * math.sin(math.pi / nb) - db,
            }
        return c

    @staticmethod
    def _ray_distance(r_point: float, r_start: float, dtheta: float) -> float:
        """Distance from a point at radius r_point to a radial ray from r_start, dtheta away."""
        along = r_point * math.cos(dtheta)
        if along >= r_start:
            return r_point * math.sin(dtheta)
        return math.sqrt(r_point**2 + r_start**2 - 2 * r_point * r_start * math.cos(dtheta))

    @cached_property
    def feature_sizes(self) -> dict[str, float]:
        """Smallest wall, channel and hole dimensions, mm, plus every clearance."""
        floor = self._offset(self.xw, self.tl)
        sizes = {
            "liner": self.tl,
            "rib": self.rib,
            "channel width": float((2 * math.pi * floor / self.n_ch - self.rib).min()),
            "channel height": self.h,
            "injector face plate": self.face,
            "fuel manifold width": self.wg,
            "fuel hole": self.df,
            "oxidizer hole": self.do,
            "coolant port": self.d_cp,
            "fuel port": self.d_fp,
            "oxidizer port": self.d_op,
            "pressure port": self.d_pc,
        }
        if self.flange:
            sizes["bolt hole"] = self.flange[4]
        return sizes | self.clearances

    @cached_property
    def features(self) -> Features:
        """Feature sizes and the passages (cut names) with what each opens into, for the
        manufacturing checks. The gas side ("chamber") opens through the nozzle exit."""
        out, ch = OUTSIDE, "chamber"
        links = [(ch, out)]
        for end in ("outlet", "inlet"):
            port, ring = f"coolant_{end}_port", f"coolant_{end}_ring"
            links += [(out, port), (port, ring), (ring, "cooling_channels")]
        links += [(out, "fuel_port"), ("fuel_port", "fuel_manifold")]
        links += [(out, "oxidizer_port"), ("oxidizer_port", "oxidizer_dome")]
        for k in range(self.ne):
            links += [("fuel_manifold", f"fuel_hole_{k}"), (f"fuel_hole_{k}", ch)]
            for side in ("outer", "inner"):
                h = f"oxidizer_hole_{k}_{side}"
                links += [("oxidizer_dome", h), (h, ch)]
        links += [
            (ch, "pressure_port_axial"),
            ("pressure_port_axial", "pressure_port_radial"),
            ("pressure_port_radial", out),
        ]
        if self.flange:
            links += [(out, f"bolt_hole_{j}") for j in range(self.flange[2])]
        passages = {n for link in links for n in link} - {out, ch}
        return Features(sizes=self.feature_sizes, passages=passages, links=links)

    @cached_property
    def oxidizer_offset(self) -> float:
        return self.s

    @cached_property
    def ring_area_ratio(self) -> float:
        """Coolant ring cross-section / total channel flow area there (smaller ring)."""
        ratios = []
        for x0, x1 in self.rings.values():
            xm = np.array([0.5 * (x0 + x1)])
            w = 2 * math.pi * float(self._offset(xm, self.tl)[0]) / self.n_ch - self.rib
            ratios.append((x1 - x0) * (self.h + self.mh) / (self.n_ch * w * self.h))
        return min(ratios)

    # -- solids --------------------------------------------------------------------------------

    @cached_property
    def _key_x(self) -> FArr:
        """Wall points needed to stay within ``CHORD_TOLERANCE_MM``, plus every feature edge
        (ring ends and mids, boss ramp corners), so wall, rings and channels share stations."""
        x, keep = self.xw, [0]
        ys = (self.rw, self.rw + self.t * self.sec)
        i = 0
        while i < len(x) - 1:
            j = i + 2
            while j < len(x):
                f = (x[i + 1 : j] - x[i]) / (x[j] - x[i])
                dev = max(
                    float(np.abs(y[i + 1 : j] - (y[i] + f * (y[j] - y[i]))).max()) for y in ys
                )
                if dev > CHORD_TOLERANCE_MM:
                    break
                j += 1
            i = j - 1
            keep.append(i)
        edges = [
            v
            for x0, x1 in self.rings.values()
            for v in (
                x0 - self.to - self.mh,
                x0 - self.to,
                x0,
                0.5 * (x0 + x1),
                x1,
                x1 + self.to,
                x1 + self.to + self.mh,
            )
        ]
        xs = np.unique(np.concatenate([x[keep], edges]))
        return np.asarray(xs[(xs >= x[0]) & (xs <= x[-1])], dtype=np.float64)

    def _stations(self, x0: float, x1: float) -> FArr:
        xs = self._key_x
        return np.unique(np.concatenate([[x0, x1], xs[(xs > x0) & (xs < x1)]]))

    def _ring(self, name: str, x0: float, x1: float) -> RevolvedPart:
        xs = self._stations(x0, x1)
        return RevolvedPart(
            name, xs, self._offset(xs, self.tl), self._offset(xs, self.tl + self.h + self.mh)
        )

    @cached_property
    def solids(self) -> Solids:
        if bad := {k: v for k, v in self.clearances.items() if v < 0}:
            raise GeometryError(f"assembly features do not fit: {bad} (see assembly_features_fit)")
        xw = self._key_x
        wall = RevolvedPart("thrust_chamber", xw, np.interp(xw, self.xw, self.rw), self.outer_r(xw))
        xb, xf, rb = self.xb, self.xf, self.rb
        parts = [
            wall,
            RevolvedPart("injector_body", np.array([xb, xf]), np.zeros(2), np.full(2, rb)),
        ]
        e = EXTEND_MM
        cuts: list[Cut] = []
        (o0, o1), (i0, i1) = self.rings["outlet"], self.rings["inlet"]
        cuts += [
            self._ring("coolant_outlet_ring", o0, o1),
            self._ring("coolant_inlet_ring", i0, i1),
        ]
        xc0, xc1 = 0.5 * (o0 + o1), 0.5 * (i0 + i1)
        xs = self._stations(xc0, xc1)
        cuts.append(
            ChannelArray(
                "cooling_channels",
                xs,
                self._offset(xs, self.tl),
                self._offset(xs, self.tl + self.h),
                count=self.n_ch,
                rib_width=self.rib,
            )
        )
        for name, (x0, x1) in (("coolant_outlet_port", (o0, o1)), ("coolant_inlet_port", (i0, i1))):
            xm = np.array([0.5 * (x0 + x1)])
            r_mid = float(self._offset(xm, self.tl + 0.5 * (self.h + self.mh))[0])
            r_top = float(self.outer_r(xm)[0]) + e
            cuts.append(
                Hole(name, _pt(xm[0], r_top, math.pi), _pt(xm[0], r_mid, math.pi), self.d_cp)
            )
        g0, g1 = self.groove
        cuts.append(
            RevolvedPart(
                "fuel_manifold",
                np.array([g0, g1]),
                np.full(2, self.re - self.wg / 2),
                np.full(2, self.re + self.wg / 2),
            )
        )
        d0, d1 = self.dome
        cuts.append(
            RevolvedPart("oxidizer_dome", np.array([d0, d1]), np.zeros(2), np.full(2, self.rd))
        )
        xg, xd = 0.5 * (g0 + g1), 0.5 * (d0 + d1)
        for k in range(self.ne):
            th = 2 * math.pi * k / self.ne
            cuts.append(
                Hole(f"fuel_hole_{k}", _pt(xf + e, self.re, th), _pt(xg, self.re, th), self.df)
            )
            for sign, side in ((+1, "outer"), (-1, "inner")):
                start = (
                    xf + e * math.cos(self.alpha),
                    self.re + sign * (self.s - e * math.sin(self.alpha)),
                )
                end = (xd, self._oxidizer_r(xd, sign))
                cuts.append(
                    Hole(f"oxidizer_hole_{k}_{side}", _pt(*start, th), _pt(*end, th), self.do)
                )
        th_f, th_p = math.pi / self.ne, 3 * math.pi / self.ne
        cuts.append(Hole("fuel_port", _pt(xg, rb + e, th_f), _pt(xg, self.re, th_f), self.d_fp))
        cuts.append(Hole("oxidizer_port", (xb - e, 0.0, 0.0), (xd, 0.0, 0.0), self.d_op))
        cuts.append(
            Hole(
                "pressure_port_axial",
                _pt(xf + e, self.r_pc, th_p),
                _pt(xg, self.r_pc, th_p),
                self.d_pc,
            )
        )
        cuts.append(
            Hole("pressure_port_radial", _pt(xg, self.r_pc, th_p), _pt(xg, rb + e, th_p), self.d_pc)
        )
        if self.flange:
            rf, tf, nb, rbc, db = self.flange
            parts.append(
                RevolvedPart("flange", np.array([xb, xb + tf]), np.full(2, rb), np.full(2, rf))
            )
            for j in range(nb):
                th = math.pi / nb + 2 * math.pi * j / nb
                cuts.append(
                    Hole(f"bolt_hole_{j}", _pt(xb - e, rbc, th), _pt(xb + tf + e, rbc, th), db)
                )
        return Solids(parts, cuts, expected_components=1)


def layout(d: Design) -> Layout:
    return Layout(d)
