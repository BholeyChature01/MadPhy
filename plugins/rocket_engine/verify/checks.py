"""Checks run on every rocket engine design (CLAUDE.md §9 sanity bounds and consistency)."""

from __future__ import annotations

import math
from collections.abc import Callable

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
from rocket_engine.cooling import MARCH_FAILED, throat_channel_width
from rocket_engine.references import (
    ALDO_ARGROW_1994,
    COLEBROOK_1939,
    ELHIRTSI_ZEBBICHE_2023,
    INCROPERA_2007,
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


def _value(design: Design, key: str) -> Value | None:
    v = design.card.get(key)
    return v if isinstance(v, Value) else None


def _no_cooling(design: Design) -> Outcome | None:
    if "channel_count" not in design.card:
        return Outcome(passed=None, message="no cooling section on this design")
    if _value(design, "max_hot_wall_temperature") is None:
        return Outcome(passed=None, message="cooling march not computed (see 'cooling')")
    return None


def _temperature_margin(value_key: str, limit_key: str, what: str) -> Callable[[Design], Outcome]:
    def fn(design: Design) -> Outcome:
        if skip := _no_cooling(design):
            return skip
        v, lim = _value(design, value_key), _value(design, limit_key)
        assert v is not None and lim is not None
        t, tl = float(v.quantity.m_as("K")), float(lim.quantity.m_as("K"))
        msg = f"max {what} {t:.0f} K vs user limit {tl:.0f} K"
        ok = t < tl
        boiling = _value(design, "cooling_boiling_segments")
        if limit_key == "coolant_wall_temperature_limit" and boiling is not None:
            nb = round(float(boiling.quantity.m))
            msg += f"; {nb} segment(s) with T_wc at or above the coolant saturation temperature"
            ok = ok and nb == 0
        return Outcome(passed=ok, message=msg, measured=v.quantity, limit=f"< {tl:.0f} K")

    return fn


def _cooling_computed(design: Design) -> Outcome:
    if "channel_count" not in design.card:
        return Outcome(passed=None, message="no cooling section on this design")
    entry = design.card.get("cooling")
    if isinstance(entry, NotComputed):
        failed = entry.reason.startswith(MARCH_FAILED)
        return Outcome(passed=False if failed else None, message=entry.reason)
    return Outcome(passed=True, message="cooling march computed")


def _outlet_pressure(design: Design) -> Outcome:
    if skip := _no_cooling(design):
        return skip
    po, pc = _value(design, "coolant_outlet_pressure"), _value(design, "chamber_pressure")
    assert po is not None and pc is not None
    a, b = float(po.quantity.m_as("bar")), float(pc.quantity.m_as("bar"))
    return Outcome(
        passed=a > b,
        message=(
            f"coolant outlet {a:.2f} bar vs chamber {b:.2f} bar; injector pressure drop not "
            "modelled until Phase 5"
        ),
        measured=po.quantity,
        limit="> chamber pressure",
    )


def _channel_width(design: Design) -> Outcome:
    if "channel_count" not in design.card:
        return Outcome(passed=None, message="no cooling section on this design")
    w = throat_channel_width(design) * 1e3
    return Outcome(
        passed=w > 0.0,
        message=f"channel width at the throat {w:.3g} mm (2 pi (r_t + t_w) / N - rib width)",
        measured=Q_(w, "mm"),
    )


def _channels_fit(design: Design) -> Outcome:
    if "channel_count" not in design.card:
        return Outcome(passed=None, message="no cooling section on this design")
    t = {k: _value(design, k) for k in ("liner_thickness", "channel_height", "wall_thickness")}
    mm = {k: float(v.quantity.m_as("mm")) for k, v in t.items() if v is not None}
    need = mm["liner_thickness"] + mm["channel_height"]
    return Outcome(
        passed=need < mm["wall_thickness"],
        message=(
            f"liner + channel height {need:.3g} mm vs wall thickness {mm['wall_thickness']:.3g} mm "
            "(the rest is the outer closeout)"
        ),
        measured=Q_(need, "mm"),
    )


def _correlation_validity(design: Design) -> Outcome:
    if skip := _no_cooling(design):
        return skip
    keys = {
        "cooling_correlation_range_segments": "outside the Dittus-Boelter range",
        "cooling_laminar_segments": "laminar (Re < 2300)",
        "cooling_conductivity_clamped_segments": "wall T outside the material table",
    }
    counts = {}
    for k in keys:
        v = _value(design, k)
        assert v is not None
        counts[k] = round(float(v.quantity.m))
    bad = [f"{counts[k]} segment(s) {what}" for k, what in keys.items() if counts[k]]
    return Outcome(
        passed=not bad,
        message="; ".join(bad) if bad else "all segments inside the correlation and table ranges",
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
                "rocket_engine.cooling_computed",
                "The cooling march completes (coolant stays single-phase, pressure stays > 0)",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                _cooling_computed,
                (SP_125.model_copy(update={"locator": "pp. 105-106, Fig. 4-27"}),),
            ),
            Check(
                "rocket_engine.hot_wall_temperature_margin",
                "Gas-side wall temperature stays below the user's allowable",
                CheckCategory.MARGIN,
                Severity.ERROR,
                _temperature_margin(
                    "max_hot_wall_temperature", "hot_wall_temperature_limit", "gas-side wall T"
                ),
                (SP_125.model_copy(update={"locator": "eq. (4-13), p. 100"}),),
            ),
            Check(
                "rocket_engine.coolant_wall_temperature_margin",
                "Coolant-side wall below the user's limit and below boiling (subcritical coolant)",
                CheckCategory.MARGIN,
                Severity.ERROR,
                _temperature_margin(
                    "max_coolant_wall_temperature",
                    "coolant_wall_temperature_limit",
                    "coolant-side wall T",
                ),
                (SP_125.model_copy(update={"locator": "pp. 105-106, Fig. 4-27"}),),
            ),
            Check(
                "rocket_engine.coolant_outlet_pressure",
                "Coolant leaves the channels above chamber pressure",
                CheckCategory.MARGIN,
                Severity.ERROR,
                _outlet_pressure,
                (COLEBROOK_1939,),
            ),
            Check(
                "rocket_engine.channel_width_positive",
                "Cooling channels have a positive width at the throat",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                _channel_width,
                (),
            ),
            Check(
                "rocket_engine.channels_fit_wall",
                "Liner plus channel height fits inside the wall thickness",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                _channels_fit,
                (),
            ),
            Check(
                "rocket_engine.cooling_correlation_validity",
                "Every cooling segment is inside the correlation and material-table ranges",
                CheckCategory.SANITY,
                Severity.WARNING,
                _correlation_validity,
                (INCROPERA_2007.model_copy(update={"locator": "eq. 8.60; locator unchecked"}),),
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
