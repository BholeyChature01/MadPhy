"""Checks run on every rocket engine design (CLAUDE.md §9 sanity bounds and consistency)."""

from __future__ import annotations

import math

import numpy as np

from madphy.core.design import Design
from madphy.core.provenance import NotComputed, Value
from madphy.core.units import Q_
from madphy.core.verification import (
    Check,
    CheckCategory,
    CheckRegistry,
    Outcome,
    Severity,
    bounds_check,
    margin_check,
)
from rocket_engine.references import (
    ALDO_ARGROW_1994,
    ELHIRTSI_ZEBBICHE_2023,
    NACA_1135,
    RP_1311_P1,
    SP_125,
)

__all__ = [
    "CONTOUR_AREA_TOLERANCE",
    "C_STAR_TOLERANCE",
    "PLUG_TANGENCY_TOLERANCE_DEG",
    "rocket_checks",
]

# Code-verification threshold, not physics: CEA's c* vs the ideal-gas c* from CEA's own chamber
# gamma_s, M and T_c. They agree to 0.03 % for RP-1311 Example 8; 1 % leaves room for
# equilibrium shifts between chamber and throat. A miss is a WARNING, never hidden.
C_STAR_TOLERANCE = 0.01


def _c_star_consistency(design: Design) -> Outcome:
    cea, ideal = (
        design.card["characteristic_velocity"],
        design.card["characteristic_velocity_ideal"],
    )
    if isinstance(cea, NotComputed) or isinstance(ideal, NotComputed):
        return Outcome(passed=None, message="c* not computed")
    dev = float(((ideal.quantity - cea.quantity) / cea.quantity).to("").magnitude)
    return Outcome(
        passed=abs(dev) <= C_STAR_TOLERANCE,
        message=(
            f"ideal-gas c* {ideal.quantity.to('m/s'):.1f~P} vs CEA c* "
            f"{cea.quantity.to('m/s'):.1f~P}: deviation {dev:+.3%} (tolerance "
            f"{C_STAR_TOLERANCE:.0%})"
        ),
        measured=ideal.quantity,
        limit=f"within {C_STAR_TOLERANCE:.0%} of CEA c*",
        margin=C_STAR_TOLERANCE - abs(dev),
    )


# Code-verification threshold: the MOC contour's exit area vs the sized exit area. The
# convergence study (docs/theory/nozzle_moc.md) gives < 0.1 % at the default 80 characteristics;
# 0.5 % leaves room across gamma and area ratio. A miss is an ERROR: the contour is wrong.
CONTOUR_AREA_TOLERANCE = 0.005


# Code-verification threshold: the plug wall is placed by mass conservation, so it must also be
# a streamline. The study in docs/theory/nozzle_moc.md gives 0.08-0.18 deg (n = 80-20); 0.5 deg
# leaves room across gamma and area ratio. A miss is an ERROR: the contour is inconsistent.
PLUG_TANGENCY_TOLERANCE_DEG = 0.5


def _contour_valid(design: Design) -> Outcome:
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


def _plug_streamline(design: Design) -> Outcome:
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


def _cylinder_positive(design: Design) -> Outcome:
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


def _contour_area(design: Design) -> Outcome:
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


def rocket_checks() -> CheckRegistry:
    rp = RP_1311_P1.model_copy(update={"locator": "eqs. (6.7), (6.11), (6.13)"})
    moc = ALDO_ARGROW_1994.model_copy(update={"locator": "p. 332"})
    return CheckRegistry(
        [
            bounds_check(
                id="rocket_engine.exit_supersonic",
                value_key="exit_mach",
                lo=Q_(1.0, ""),
                hi=None,
                citations=(NACA_1135.model_copy(update={"locator": "eq. (80)"}),),
                description="Exit flow is supersonic (A_e/A_t > 1 on the supersonic branch)",
            ),
            margin_check(
                id="rocket_engine.cf_below_ideal_max",
                value_key="thrust_coefficient",
                limit="thrust_coefficient_max",
                kind="max",
                citations=(rp,),
                description="C_F below the ideal vacuum limit C_F,max(gamma_chamber)",
            ),
            margin_check(
                id="rocket_engine.tc_above_fuel_temperature",
                value_key="chamber_temperature",
                limit="fuel_temperature",
                kind="min",
                citations=(RP_1311_P1.model_copy(update={"locator": "ch. 6"}),),
                description="Adiabatic combustion: chamber temperature above the fuel's",
            ),
            margin_check(
                id="rocket_engine.tc_above_oxidizer_temperature",
                value_key="chamber_temperature",
                limit="oxidizer_temperature",
                kind="min",
                citations=(RP_1311_P1.model_copy(update={"locator": "ch. 6"}),),
                description="Adiabatic combustion: chamber temperature above the oxidizer's",
            ),
            Check(
                "rocket_engine.nozzle_contour_valid",
                "Nozzle wall contour is a valid profile (x increasing, r > 0)",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                _contour_valid,
                (moc,),
            ),
            Check(
                "rocket_engine.nozzle_contour_mass_conservation",
                "Contour exit area matches the sized exit area (mass conservation)",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                _contour_area,
                (moc, NACA_1135.model_copy(update={"locator": "eq. (80)"})),
            ),
            Check(
                "rocket_engine.chamber_cylinder_positive",
                "Chamber inputs (L*, contraction ratio, convergent angle) leave a cylinder > 0",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                _cylinder_positive,
                (SP_125.model_copy(update={"locator": "p. 88, eq. (4-5), Fig. 4-9"}),),
            ),
            Check(
                "rocket_engine.plug_wall_is_streamline",
                "Aerospike plug wall (placed by mass conservation) follows the local flow",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                _plug_streamline,
                (ELHIRTSI_ZEBBICHE_2023.model_copy(update={"locator": "sec. 2.2"}),),
            ),
            Check(
                "rocket_engine.c_star_ideal_gas_consistency",
                "CEA c* agrees with the ideal-gas c* from CEA's chamber gamma, M and T_c",
                CheckCategory.CONSISTENCY,
                Severity.WARNING,
                _c_star_consistency,
                (rp, NACA_1135.model_copy(update={"locator": "eqs. (43)-(45)"})),
            ),
        ]
    )
