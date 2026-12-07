"""Method of characteristics (MOC) for steady, irrotational, isentropic perfect-gas flow.

Planar or axisymmetric. Lengths are nondimensional (throat half-height or throat radius = 1);
velocities are nondimensional by the stagnation speed of sound a0. Pure floats inside; the
``@model`` wrappers in ``bell.py`` / ``aerospike.py`` put units on the boundary.

Equations: Aldo & Argrow (1994), NASA N94-23656, p. 332, eq. (1a) characteristic
``dy/dx = lambda_pm = tan(theta +/- mu)`` and eq. (1b) compatibility
``(Vx^2 - a^2) dVx + [2 Vx Vy - (Vx^2 - a^2) lambda] dVy - sigma a^2 Vy / y dx = 0``
(sigma = 0 planar, 1 axisymmetric), solved with the second-order average-property Euler
predictor-corrector the same page describes. Perfect-gas speed of sound
``a^2 / a0^2 = 1 - (gamma - 1)/2 V^2`` follows from NACA Report 1135 eq. (43) (T/T0) with
a ~ sqrt(T). Prandtl-Meyer state at the sharp corner (locally 2-D, Aldo & Argrow p. 332):
nu(M) = theta, NACA Report 1135 eq. (171).

Minimum-length nozzle (Aldo & Argrow p. 332, Fig. 1): straight sonic line OA, centered
expansion at the corner A up to the initial wall angle theta*; kernel OAB; uniform exit flow
behind the straight terminating characteristic BC; the wall is the streamline through A and C.
theta* is found so the axis Mach number at B equals the design exit Mach number.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import brentq

from rocket_engine.gasdyn.isentropic import _area_ratio, _nu

__all__ = ["MinimumLengthNozzle", "Point", "minimum_length_nozzle"]

_CORRECTOR_STEPS = 4
# theta_i = theta* (i/n)^4: characteristics compressed toward the sonic line (Aldo & Argrow
# p. 333). Exponent from the convergence study in docs/theory/nozzle_moc.md (2 converges slowly).
_COMPRESSION = 4.0


@dataclass(frozen=True, slots=True)
class Point:
    x: float
    y: float
    vx: float
    vy: float


def _a2(vx: float, vy: float, g: float) -> float:
    return 1.0 - 0.5 * (g - 1.0) * (vx * vx + vy * vy)


def _theta_mu(vx: float, vy: float, g: float) -> tuple[float, float]:
    mach = math.sqrt((vx * vx + vy * vy) / _a2(vx, vy, g))
    return math.atan2(vy, vx), math.asin(1.0 / mach)


def _coeffs(
    vx: float, vy: float, y: float, sign: int, g: float, sigma: float
) -> tuple[float, float, float, float]:
    """lambda, Q, R, S of eq. (1a)/(1b) for the C+ (sign=1) or C- (sign=-1) characteristic."""
    theta, mu = _theta_mu(vx, vy, g)
    lam = math.tan(theta + sign * mu)
    a2 = _a2(vx, vy, g)
    q = vx * vx - a2
    r = 2.0 * vx * vy - q * lam
    s = sigma * a2 * vy / y if y > 0.0 else 0.0
    return lam, q, r, s


def _interior(pp: Point, pm: Point, g: float, sigma: float) -> Point:
    """New point at the crossing of the C+ through ``pp`` and the C- through ``pm``."""
    cp, cm = pp, pm  # property points for the coefficients (predictor: the known points)
    new = pp
    for _ in range(_CORRECTOR_STEPS):
        lp, qp, rp, sp = _coeffs(cp.vx, cp.vy, cp.y, 1, g, sigma)
        lm, qm, rm, sm = _coeffs(cm.vx, cm.vy, cm.y, -1, g, sigma)
        x = (pm.y - pp.y - lm * pm.x + lp * pp.x) / (lp - lm)
        y = pp.y + lp * (x - pp.x)
        # qp*dvx + rp*dvy = sp*dx (C+), qm*dvx + rm*dvy = sm*dx (C-), with dv from each point
        bp = qp * pp.vx + rp * pp.vy + sp * (x - pp.x)
        bm = qm * pm.vx + rm * pm.vy + sm * (x - pm.x)
        det = qp * rm - qm * rp
        vx = (bp * rm - bm * rp) / det
        vy = (qp * bm - qm * bp) / det
        new = Point(x, y, vx, vy)
        cp = _avg(pp, new)
        cm = _avg(pm, new)
    return new


def _axis(pm: Point, g: float, sigma: float) -> Point:
    """New point on the axis (y = 0, Vy = 0) reached by the C- through ``pm``."""
    s_pm = _coeffs(pm.vx, pm.vy, pm.y, -1, g, sigma)[3]
    cm = pm
    new = pm
    for _ in range(_CORRECTOR_STEPS):
        lm, qm, rm, _ = _coeffs(cm.vx, cm.vy, cm.y, -1, g, sigma)
        x = pm.x - pm.y / lm
        # On the axis a^2 Vy / y -> a^2 dVy/dy; dVy/dy is estimated as Vy/y at pm, and the
        # source term is averaged between pm and the axis point like the other coefficients.
        s_axis = sigma * _a2(new.vx, 0.0, g) * pm.vy / pm.y
        sm = 0.5 * (s_pm + s_axis)
        vx = pm.vx + (rm * pm.vy + sm * (x - pm.x)) / qm
        new = Point(x, 0.0, vx, 0.0)
        cm = _avg(pm, new)
    return new


def _avg(a: Point, b: Point) -> Point:
    return Point(0.5 * (a.x + b.x), 0.5 * (a.y + b.y), 0.5 * (a.vx + b.vx), 0.5 * (a.vy + b.vy))


def _velocity(mach: float, theta: float, g: float) -> tuple[float, float]:
    v = mach / math.sqrt(1.0 + 0.5 * (g - 1.0) * mach * mach)  # V/a0 from M
    return v * math.cos(theta), v * math.sin(theta)


def _mach_from_nu(nu: float, g: float) -> float:
    if nu <= 0.0:
        return 1.0
    return float(brentq(lambda m: _nu(m, g) - nu, 1.0, 1e3, xtol=1e-14))


def _mach(p: Point, g: float) -> float:
    return math.sqrt((p.vx * p.vx + p.vy * p.vy) / _a2(p.vx, p.vy, g))


def _kernel(theta_star: float, n: int, g: float, sigma: float) -> list[list[Point]]:
    """Kernel OAB: rows[i][j] = crossing of the i-th C- from A with the j-th C+ (j = i: axis)."""
    rows: list[list[Point]] = []
    for i in range(1, n + 1):
        theta = theta_star * (i / n) ** _COMPRESSION
        vx, vy = _velocity(_mach_from_nu(theta, g), theta, g)
        corner = Point(0.0, 1.0, vx, vy)
        row: list[Point] = []
        for j in range(i):
            up = row[-1] if row else corner  # upstream on this C-
            if j == i - 1:
                row.append(_axis(up, g, sigma))
            else:
                row.append(_interior(rows[i - 2][j], up, g, sigma))
        rows.append(row)
    return rows


@dataclass(frozen=True)
class MinimumLengthNozzle:
    """Wall contour (nondimensional) and design data of a minimum-length nozzle."""

    x: NDArray[np.float64]
    y: NDArray[np.float64]
    theta_wall: NDArray[np.float64]
    theta_star: float
    mach_exit: float


def minimum_length_nozzle(
    mach_exit: float, gamma: float, *, axisymmetric: bool, n_char: int = 80
) -> MinimumLengthNozzle:
    """Design the minimum-length nozzle for a uniform, parallel exit flow at ``mach_exit``."""
    if not mach_exit > 1.0:
        raise ValueError(f"exit Mach number must be > 1, got {mach_exit}")
    if not gamma > 1.0:
        raise ValueError(f"gamma must be > 1, got {gamma}")
    g, sigma, n = gamma, 1.0 if axisymmetric else 0.0, n_char

    def miss(theta_star: float) -> float:
        try:
            return _mach(_kernel(theta_star, n, g, sigma)[-1][-1], g) - mach_exit
        except ValueError:  # expanded past the limiting velocity: far too much turning
            return math.inf

    planar = 0.5 * _nu(mach_exit, g)  # exact planar answer; axisymmetric needs less turning
    theta_star = float(brentq(miss, 0.05 * planar, 1.05 * planar, xtol=1e-12))
    kernel = _kernel(theta_star, n, g, sigma)
    b = kernel[-1][-1]
    mach_b = _mach(b, g)

    # Transition region ABC: Goursat problem between AB (last C- from A) and BC (uniform C+).
    vxf = b.vx
    mu_f = math.asin(1.0 / mach_b)
    ye_guess = _area_ratio(mach_b, g) ** (0.5 if axisymmetric else 1.0)
    s_end = 1.5 * ye_guess / math.sin(mu_f)
    n_cols = 2 * n
    bc = [
        Point(b.x + s * math.cos(mu_f), s * math.sin(mu_f), vxf, 0.0)
        for s in np.linspace(0.0, s_end, n_cols + 1)
    ]
    # lines[j] = the j-th C+ beyond AB; it starts on AB (j=0 just below A, j=n-1 at B)
    lines: list[list[Point]] = [[p] for p in kernel[n - 1]]
    lines[-1] = bc  # the C+ from B is BC
    for k in range(1, n_cols + 1):
        for j in range(n - 2, -1, -1):
            lines[j].append(_interior(lines[j][k - 1], lines[j + 1][k], g, sigma))

    # Wall: streamline from A, crossing each C+ in turn (Aldo & Argrow p. 332, dy/dx = tan theta).
    wall = [(0.0, 1.0, theta_star)]
    for line in lines:
        wall.append(_cross(wall[-1], line, g))
    xs, ys, ts = (np.array(v, dtype=np.float64) for v in zip(*wall, strict=True))
    return MinimumLengthNozzle(xs, ys, ts, theta_star, mach_b)


def _cross(
    start: tuple[float, float, float], line: list[Point], g: float
) -> tuple[float, float, float]:
    """Where the streamline leaving ``start`` meets the polyline ``line``; predictor-corrector."""
    x0, y0, t0 = start
    slope_theta = t0
    for _ in range(_CORRECTOR_STEPS):
        hit = _intersect(x0, y0, math.tan(slope_theta), line)
        if hit is None:
            raise ValueError("wall streamline left the characteristic net; refine the net")
        x, y, t = hit
        slope_theta = 0.5 * (t0 + t)
    return x, y, t


def _intersect(
    x0: float, y0: float, m: float, line: list[Point]
) -> tuple[float, float, float] | None:
    for a, b in pairwise(line):
        # f(p) = (y - y0) - m (x - x0), sign change along the segment
        fa = (a.y - y0) - m * (a.x - x0)
        fb = (b.y - y0) - m * (b.x - x0)
        if fa == 0.0 or fa * fb < 0.0:
            s = fa / (fa - fb) if fa != fb else 0.0
            x = a.x + s * (b.x - a.x)
            y = a.y + s * (b.y - a.y)
            vx = a.vx + s * (b.vx - a.vx)
            vy = a.vy + s * (b.vy - a.vy)
            return x, y, math.atan2(vy, vx)
    return None
