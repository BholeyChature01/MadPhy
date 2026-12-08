"""Heat-transfer and friction correlations for the regenerative-cooling march (SI floats).

Plain float functions because the march calls them thousands of times; the march itself is the
cited ``@model`` (``rocket_engine.cooling.march``) and lists every source below. Validity ranges
are checked by the march and reported, not enforced here.

- Bartz:            NASA SP-125 eq. (4-13), p. 100; sigma eq. (4-14), p. 101 (Bartz 1957).
- T_aw:             T_s + r (T_0 - T_s), NASA TP-2862 eq. (8), p. 10; r = Pr^(1/3) for a
                    turbulent boundary layer (Kays & Crawford; locator unchecked).
- Gnielinski:       Nu = (f/8)(Re - 1000) Pr / (1 + 12.7 (f/8)^0.5 (Pr^(2/3) - 1)) (Gnielinski
                    1975), f from Petukhov's smooth-tube fit (0.790 ln Re - 1.64)^-2; stated
                    range 3000 <= Re <= 5e6, 0.5 <= Pr <= 2000 (Incropera eqs. 8.62 and 8.21,
                    locator unchecked). Replaced Dittus-Boelter (Re > 1e4 only), which stays for
                    comparison.
- Dittus-Boelter:   Nu = 0.023 Re^0.8 Pr^0.4 (Dittus & Boelter 1930; form per Winterton 1998).
- Taylor:           Nu_b = 0.023 Re_b^0.8 Pr_b^0.4 (T_w/T_b)^-(0.57 - 1.59/(x/D)), bulk
                    properties, for hydrogen including supercritical pressure; NASA TM X-52437
                    (Taylor 1968) eq. (1), p. 1, restating TN D-4332; fitted to 4622 straight
                    heated-tube points; range Table I, p. 4 (x/D 2-252, T_w/T_b 1.1-27.6,
                    Re_b 7500-1.38e7). Stated accuracy: 87 % of points within +/-25 % away from
                    the critical region, 40 % within +/-25 % near it (inlet 45 R < T_i < T* and
                    p_c < p_i < 530 psia), p. 1. Opt-in (``coolant_correlation="taylor"``).
- Colebrook:        1/sqrt(f) = -2 log10(e/(3.7 D) + 2.51/(Re sqrt(f))) (Colebrook 1939);
                    laminar f = 64/Re below Re = 2300 (Incropera ch. 8, locator unchecked).
- Fin efficiency:   eta = tanh(mL)/(mL), adiabatic-tip straight fin (Incropera Table 3.4,
                    locator unchecked).
"""

from __future__ import annotations

import math

from scipy.optimize import brentq

__all__ = [
    "LAMINAR_LIMIT_RE",
    "TAYLOR_RANGE",
    "adiabatic_wall_temperature",
    "bartz",
    "bartz_sigma",
    "colebrook",
    "darcy_friction",
    "dittus_boelter",
    "fin_efficiency",
    "gnielinski",
    "petukhov_smooth_friction",
    "taylor",
    "taylor_in_range",
    "turbulent_recovery_factor",
]

LAMINAR_LIMIT_RE = 2300.0
"""Pipe-flow transition Reynolds number used to switch to f = 64/Re (Incropera ch. 8)."""


def bartz(
    *,
    throat_diameter: float,
    curvature_ratio: float,
    viscosity: float,
    cp: float,
    prandtl: float,
    chamber_pressure: float,
    c_star: float,
    area_ratio: float,
    sigma: float,
) -> float:
    """Gas-side h_g [W/(m^2 K)], SP-125 eq. (4-13) in SI (g drops out).

    ``curvature_ratio`` is R/r_t (throat radius of curvature over throat radius), so
    D_t/R = 2/curvature_ratio. ``area_ratio`` is the local A/A_t. Properties are chamber
    (stagnation) values.
    """
    return float(
        0.026 / throat_diameter**0.2
        * viscosity**0.2 * cp / prandtl**0.6
        * (chamber_pressure / c_star) ** 0.8
        * (2.0 / curvature_ratio) ** 0.1
        * area_ratio**-0.9
        * sigma
    )  # fmt: skip


def bartz_sigma(*, wall_to_stagnation: float, mach: float, gamma: float) -> float:
    """Property-variation factor sigma, SP-125 eq. (4-14); ``wall_to_stagnation`` = T_wg/T_0."""
    s = 1.0 + 0.5 * (gamma - 1.0) * mach**2
    return float(1.0 / ((0.5 * wall_to_stagnation * s + 0.5) ** 0.68 * s**0.12))


def turbulent_recovery_factor(prandtl: float) -> float:
    return float(prandtl ** (1.0 / 3.0))


def adiabatic_wall_temperature(t0: float, mach: float, gamma: float, recovery: float) -> float:
    """T_aw = T_s + r (T_0 - T_s), TP-2862 eq. (8), with isentropic T_s."""
    ts = t0 / (1.0 + 0.5 * (gamma - 1.0) * mach**2)
    return ts + recovery * (t0 - ts)


def dittus_boelter(reynolds: float, prandtl: float) -> float:
    """Nusselt number, heating form."""
    return float(0.023 * reynolds**0.8 * prandtl**0.4)


TAYLOR_RANGE = {"reynolds": (7.5e3, 1.38e7), "wall_to_bulk": (1.1, 27.6), "x_over_d": (2.0, 252.0)}
"""Range of the data behind Taylor's eq. (1): NASA TM X-52437 Table I, p. 4."""


def taylor(reynolds: float, prandtl: float, wall_to_bulk: float, x_over_d: float) -> float:
    """Nusselt number at bulk properties, NASA TM X-52437 eq. (1) (hydrogen)."""
    exponent = -(0.57 - 1.59 / x_over_d)
    return float(0.023 * reynolds**0.8 * prandtl**0.4 * wall_to_bulk**exponent)


def taylor_in_range(reynolds: float, wall_to_bulk: float, x_over_d: float) -> bool:
    values = {"reynolds": reynolds, "wall_to_bulk": wall_to_bulk, "x_over_d": x_over_d}
    return all(lo <= values[key] <= hi for key, (lo, hi) in TAYLOR_RANGE.items())


def petukhov_smooth_friction(reynolds: float) -> float:
    """Smooth-tube Darcy friction factor (0.790 ln Re - 1.64)^-2, Gnielinski's basis."""
    return float((0.790 * math.log(reynolds) - 1.64) ** -2)


def gnielinski(reynolds: float, prandtl: float) -> float:
    """Nusselt number; roughness not credited (smooth-tube f, conservative)."""
    if reynolds <= 1000.0:  # Nu <= 0: the correlation has no laminar branch
        raise ValueError(f"Gnielinski: laminar coolant flow (Re = {reynolds:.0f}), no correlation")
    f8 = petukhov_smooth_friction(reynolds) / 8.0
    return float(
        f8
        * (reynolds - 1000.0)
        * prandtl
        / (1.0 + 12.7 * math.sqrt(f8) * (prandtl ** (2 / 3) - 1.0))
    )


def colebrook(reynolds: float, relative_roughness: float) -> float:
    """Darcy friction factor from the implicit Colebrook equation (solved for 1/sqrt(f))."""

    def residual(x: float) -> float:  # x = 1/sqrt(f)
        return x + 2.0 * math.log10(relative_roughness / 3.7 + 2.51 * x / reynolds)

    x = brentq(residual, 1.0, 100.0, xtol=1e-14, rtol=1e-14)
    return float(1.0 / x**2)


def darcy_friction(reynolds: float, relative_roughness: float) -> float:
    if reynolds < LAMINAR_LIMIT_RE:
        return 64.0 / reynolds
    return colebrook(reynolds, relative_roughness)


def fin_efficiency(ml: float) -> float:
    """Straight fin, adiabatic tip: tanh(mL)/(mL); ``ml`` = m L > 0."""
    return math.tanh(ml) / ml
