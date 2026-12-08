"""Regenerative cooling: 1D axial march along the bell wall (L1, CLAUDE.md §7.5).

Geometry: the Phase 3 inner wall (chamber cylinder, straight convergent, MOC divergent), split
into segments of about ``STEP_M`` of wall length; each segment is one control volume with its
properties at the segment midpoint. N straight axial channels of height h and rib (land) width
w_rib sit behind a liner of thickness t_w; channel width w = 2 pi (r + t_w) / N - w_rib. The
channel geometry comes from a station table (``ChannelStation``): h, w_rib and t_w interpolate
linearly in x between stations, N steps at each station's x (a bifurcation), and segments
outside the table hold the end station's values (counted in ``stations_held``). One station is
the constant-channel case.

Per segment, with the coolant bulk state known (counter-flow: coolant enters at the nozzle exit
and leaves at the injector face), solve for the gas-side wall temperature T_wg so that, per
channel pitch,

    gas:        q s_h = h_g(T_wg) (T_aw - T_wg) s_h                 Bartz, SP-125 (4-13)/(4-14)
    liner:      q s_h = k (T_wg - T_wc) s_m / t_w                   1D conduction, no axial
    coolant:    q s_h = h_c (T_wc - T_b) (w + 2 eta h)              Gnielinski + fin (rib)

with s_h = 2 pi r / N (gas-side arc), s_m = 2 pi (r + t_w/2) / N, eta = tanh(mL)/(mL),
m = sqrt(2 h_c / (k w_rib)), L = h. Then the coolant takes the heat (enthalpy balance) and loses
pressure dp = f (ds / D_h) rho v^2 / 2 (Darcy, Colebrook) plus the momentum (acceleration) term
dp = -G dv of steady quasi-1D flow between segments (v = G / rho, G the local mass flux; heating,
area change and bifurcations all accelerate the coolant; NASA TN D-7207 p. 11 counts both
terms). Inlet pressure is the static pressure in the first segment: no manifold entry or exit
losses. The energy balance uses static enthalpy (kinetic energy left out). Coolant properties
from CoolProp at
(p, h). Wall conductivity from the sourced material table; outside its range the end value is
used and the segment is counted in ``conductivity_clamped`` (reported by a check).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import brentq

from madphy.materials import load_material
from rocket_engine.cooling import correlations as k
from rocket_engine.cooling.coolant import coolant_for
from rocket_engine.gasdyn.isentropic import _area_ratio

__all__ = [
    "STEP_M",
    "ChannelStation",
    "CoolingInputs",
    "CoolingResult",
    "channel_layout",
    "march",
    "segment_geometry",
]

STEP_M = 1.0e-3
"""Wall-length step of the march (discretization, not physics; refinement test in tests)."""

GN_RE_RANGE, GN_PR_RANGE = (3.0e3, 5.0e6), (0.5, 2000.0)  # Gnielinski range (Incropera eq. 8.62)

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]


@dataclass(frozen=True)
class ChannelStation:
    """Channel geometry at one axial station (SI; x = 0 at the throat, positive downstream)."""

    x: float
    count: int
    height: float
    rib_width: float
    liner_thickness: float


def segment_geometry(
    stations: tuple[ChannelStation, ...], xm: FloatArray
) -> tuple[IntArray, FloatArray, FloatArray, FloatArray]:
    """Per-segment (count, height, rib width, liner thickness) at the midpoints ``xm``.

    Lengths interpolate linearly between stations and hold the end values outside the table;
    the count is the count of the last station at or upstream of x (the first station's count
    upstream of the table).
    """
    st = sorted(stations, key=lambda s: s.x)
    sx = np.array([s.x for s in st])
    idx = np.clip(np.searchsorted(sx, xm, side="right") - 1, 0, len(st) - 1)
    count = np.array([s.count for s in st], dtype=np.int64)[idx]

    def lin(attr: str) -> FloatArray:
        return np.asarray(np.interp(xm, sx, [getattr(s, attr) for s in st]), dtype=np.float64)

    return count, lin("height"), lin("rib_width"), lin("liner_thickness")


@dataclass(frozen=True)
class CoolingInputs:
    """Everything the march needs, in SI floats (hashable, so the march can be cached)."""

    wall_x: tuple[float, ...]  # inner-wall profile, injector face to exit [m]
    wall_r: tuple[float, ...]
    throat_radius: float
    chamber_temperature: float
    gamma: float
    chamber_pressure: float
    c_star: float
    viscosity: float
    cp: float
    prandtl: float
    stations: tuple[ChannelStation, ...]
    roughness: float
    curvature_ratio: float
    mass_flow: float
    inlet_temperature: float
    inlet_pressure: float
    coolant: str  # CEA propellant name
    material: str
    step: float = STEP_M
    # Taylor (NASA TM X-52437) is opt-in, for hydrogen; designs use Gnielinski (owner's choice)
    coolant_correlation: Literal["gnielinski", "taylor"] = "gnielinski"


@dataclass(frozen=True)
class CoolingResult:
    x: FloatArray  # segment midpoints [m]
    hot_wall_temperature: FloatArray
    coolant_wall_temperature: FloatArray
    heat_flux: FloatArray  # gas side [W/m^2]
    coolant_temperature: FloatArray  # bulk, per segment
    coolant_pressure: FloatArray
    channel_width: FloatArray
    channel_count: IntArray
    channel_height: FloatArray
    rib_width: FloatArray
    liner_thickness: FloatArray
    reynolds: FloatArray
    coolant_prandtl: FloatArray
    wall_radius: FloatArray  # gas-side wall radius at the segment midpoint [m]
    gas_pressure: FloatArray  # local static gas pressure, isentropic (NACA 1135 eq. 44) [Pa]
    heat_load: float  # total [W]
    coolant_enthalpy_rise: float  # m_dot * (h_out - h_in) [W]
    outlet_temperature: float
    outlet_pressure: float
    momentum_pressure_drop: float  # part of inlet - outlet pressure from acceleration [Pa]
    boiling: int  # segments with T_wc >= T_sat (subcritical coolant)
    correlation_out_of_range: int  # segments outside the selected correlation's range
    laminar: int
    conductivity_clamped: int
    stations_held: int  # segments outside the station table's x range (end values held)


def _segments(x: FloatArray, r: FloatArray, step: float) -> tuple[FloatArray, FloatArray]:
    xs, rs = [x[:1]], [r[:1]]
    for i in range(len(x) - 1):
        n = max(1, math.ceil(math.hypot(x[i + 1] - x[i], r[i + 1] - r[i]) / step))
        t = np.arange(1, n + 1) / n
        xs.append(x[i] + t * (x[i + 1] - x[i]))
        rs.append(r[i] + t * (r[i + 1] - r[i]))
    return np.concatenate(xs), np.concatenate(rs)


@dataclass(frozen=True)
class ChannelLayout:
    """Wall segments and the channel geometry on them (no thermal solution)."""

    x: FloatArray  # segment midpoints
    r: FloatArray
    ds: FloatArray  # segment wall length
    count: IntArray
    height: FloatArray
    rib_width: FloatArray
    liner_thickness: FloatArray
    width: FloatArray  # 2 pi (r + t_w) / N - w_rib
    held: int  # segments outside the station table's x range


def channel_layout(
    wall_x: tuple[float, ...],
    wall_r: tuple[float, ...],
    stations: tuple[ChannelStation, ...],
    step: float = STEP_M,
) -> ChannelLayout:
    xs, rs = _segments(np.asarray(wall_x), np.asarray(wall_r), step)
    xm, rm = 0.5 * (xs[1:] + xs[:-1]), 0.5 * (rs[1:] + rs[:-1])
    n, h, rib, tw = segment_geometry(stations, xm)
    sx = [s.x for s in stations]
    held = int(np.sum((xm < min(sx)) | (xm > max(sx)))) if len(sx) > 1 else 0
    width = 2.0 * math.pi * (rm + tw) / n - rib
    return ChannelLayout(xm, rm, np.hypot(np.diff(xs), np.diff(rs)), n, h, rib, tw, width, held)


def _mach(area_ratio: float, gamma: float, supersonic: bool) -> float:
    if area_ratio <= 1.0 + 1e-12:
        return 1.0
    lo, hi = (1.0, 100.0) if supersonic else (1e-9, 1.0)
    return float(brentq(lambda m: _area_ratio(m, gamma) - area_ratio, lo, hi, xtol=1e-12))


@lru_cache(maxsize=16)
def march(c: CoolingInputs) -> CoolingResult:
    k_table = load_material(c.material).table("conductivity")
    kt, kv = np.asarray(k_table.temperature_k), np.asarray(k_table.values)

    def kwall(t: float) -> float:
        return float(np.interp(t, kt, kv))  # clamps outside the table; counted below

    cool = coolant_for(c.coolant)
    lay = channel_layout(c.wall_x, c.wall_r, c.stations, c.step)
    xm, rm, ds, width, held = lay.x, lay.r, lay.ds, lay.width, lay.held
    n, h_ch, w_rib, tw = lay.count, lay.height, lay.rib_width, lay.liner_thickness
    n_seg = len(xm)
    if np.any(width <= 0.0):
        raise ValueError("channel width <= 0 somewhere; see check channel_width_positive")
    dh = 2.0 * width * h_ch / (width + h_ch)
    dt = 2.0 * c.throat_radius
    recovery = k.turbulent_recovery_factor(c.prandtl)

    out = {key: np.zeros(n_seg) for key in ("twg", "twc", "q", "tb", "p", "re", "pr", "pg")}
    p, h = c.inlet_pressure, cool.enthalpy(c.inlet_temperature, c.inlet_pressure)
    h_in = h
    q_total = wetted = dp_momentum = 0.0
    boiling = db_bad = laminar = clamped = 0
    g_prev = v_prev = None
    for i in reversed(range(n_seg)):  # counter-flow: exit -> injector face
        s = cool.state(p, h)
        g = c.mass_flow / (n[i] * width[i] * h_ch[i])  # coolant mass flux per channel
        if g_prev is not None and v_prev is not None:  # momentum from the previous segment
            dpm = 0.5 * (g + g_prev) * (g / s.density - v_prev)
            p -= dpm
            dp_momentum += dpm
            if p <= 0.0:
                raise ValueError(f"coolant pressure exhausted at x = {xm[i] * 1e3:.1f} mm")
            s = cool.state(p, h)
        g_prev, v_prev = g, g / s.density
        re = g * dh[i] / s.viscosity
        x_d = (wetted + 0.5 * ds[i]) / dh[i]  # from the coolant inlet (Taylor's x/D)

        def h_coolant(
            twc: float, re: float = re, pr: float = s.prandtl, kc: float = s.conductivity,
            tb: float = s.temperature, x_d: float = x_d, d: float = dh[i],
        ) -> float:  # fmt: skip
            if c.coolant_correlation == "taylor":
                # T_wc < T_b only at the solver's lower bracket (heat flows into the coolant);
                # below x/D = 2 (range end) the entrance term grows without bound: hold x/D there
                x_min = k.TAYLOR_RANGE["x_over_d"][0]
                return k.taylor(re, pr, max(twc / tb, 1.0), max(x_d, x_min)) * kc / d
            return k.gnielinski(re, pr) * kc / d

        mach = _mach((rm[i] / c.throat_radius) ** 2, c.gamma, supersonic=xm[i] > 0.0)
        taw = k.adiabatic_wall_temperature(c.chamber_temperature, mach, c.gamma, recovery)
        s_h = 2.0 * math.pi * rm[i] / n[i]
        s_m = 2.0 * math.pi * (rm[i] + 0.5 * tw[i]) / n[i]

        def q_gas(twg: float, i: int = i, mach: float = mach, taw: float = taw) -> float:
            sigma = k.bartz_sigma(
                wall_to_stagnation=twg / c.chamber_temperature, mach=mach, gamma=c.gamma
            )
            hg = k.bartz(
                throat_diameter=dt, curvature_ratio=c.curvature_ratio, viscosity=c.viscosity,
                cp=c.cp, prandtl=c.prandtl, chamber_pressure=c.chamber_pressure,
                c_star=c.c_star, area_ratio=(rm[i] / c.throat_radius) ** 2, sigma=sigma,
            )  # fmt: skip
            return hg * (taw - twg)

        def coolant_side_wall(twg: float, q: float, s_m: float = s_m, t: float = tw[i]) -> float:
            twc = twg
            for _ in range(20):  # fixed point on k(T_mean); converges in a few steps
                new = twg - q * t / (kwall(0.5 * (twg + twc)) * s_m)
                if abs(new - twc) < 1e-9:
                    break
                twc = new
            return new

        def residual(twg: float, s_h: float = s_h, i: int = i, tb: float = s.temperature) -> float:
            q = q_gas(twg) * s_h
            twc = coolant_side_wall(twg, q)
            hc = h_coolant(twc)
            ml = math.sqrt(2.0 * hc / (kwall(twc) * w_rib[i])) * h_ch[i]
            return float(q - hc * (twc - tb) * (width[i] + 2.0 * k.fin_efficiency(ml) * h_ch[i]))

        twg = float(brentq(residual, s.temperature, taw, xtol=1e-6))
        qf = q_gas(twg)
        twc = coolant_side_wall(twg, qf * s_h)
        out["twg"][i], out["twc"][i], out["q"][i] = twg, twc, qf
        out["tb"][i], out["p"][i], out["re"][i], out["pr"][i] = s.temperature, p, re, s.prandtl
        gm = c.gamma
        out["pg"][i] = c.chamber_pressure * (1.0 + 0.5 * (gm - 1.0) * mach**2) ** (-gm / (gm - 1.0))

        tsat = cool.saturation_temperature(p)
        boiling += int(tsat is not None and twc >= tsat)
        if c.coolant_correlation == "taylor":
            db_bad += int(not k.taylor_in_range(re, twc / s.temperature, x_d))
        else:
            db_bad += int(
                not GN_RE_RANGE[0] <= re <= GN_RE_RANGE[1]
                or not GN_PR_RANGE[0] <= s.prandtl <= GN_PR_RANGE[1]
            )
        laminar += int(re < k.LAMINAR_LIMIT_RE)
        clamped += int(not (kt[0] <= twc and twg <= kt[-1]))

        dq = qf * 2.0 * math.pi * rm[i] * ds[i]
        q_total += dq
        f = k.darcy_friction(re, c.roughness / dh[i])
        p -= f * ds[i] / dh[i] * g * g / (2.0 * s.density)
        if p <= 0.0:
            raise ValueError(f"coolant pressure exhausted at x = {xm[i] * 1e3:.1f} mm")
        h += dq / c.mass_flow
        wetted += ds[i]

    return CoolingResult(
        x=xm,
        hot_wall_temperature=out["twg"],
        coolant_wall_temperature=out["twc"],
        heat_flux=out["q"],
        coolant_temperature=out["tb"],
        coolant_pressure=out["p"],
        channel_width=width,
        channel_count=n,
        channel_height=h_ch,
        rib_width=w_rib,
        liner_thickness=tw,
        reynolds=out["re"],
        coolant_prandtl=out["pr"],
        wall_radius=rm,
        gas_pressure=out["pg"],
        heat_load=q_total,
        coolant_enthalpy_rise=c.mass_flow * (h - h_in),
        outlet_temperature=cool.state(p, h).temperature,
        outlet_pressure=p,
        momentum_pressure_drop=dp_momentum,
        boiling=boiling,
        correlation_out_of_range=db_bad,
        laminar=laminar,
        conductivity_clamped=clamped,
        stations_held=held,
    )
