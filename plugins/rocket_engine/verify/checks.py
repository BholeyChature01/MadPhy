"""Checks run on every rocket engine design (CLAUDE.md §9 sanity bounds and consistency)."""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np

from madphy.core.design import Design
from madphy.core.errors import GeometryError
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
from madphy.manufacturing import Features, list_rules, load_rules, manufacturing_checks
from madphy.materials import MaterialError, load_material
from rocket_engine.cooling import MARCH_FAILED, channel_widths
from rocket_engine.geometry.layout import VARYING_STATIONS, has_assembly, layout
from rocket_engine.injector import INJECTOR_FAILED
from rocket_engine.nozzle.bell import SAUER_COMPARED_MIN_RATIO
from rocket_engine.references import (
    ALDO_ARGROW_1994,
    COLEBROOK_1939,
    ELHIRTSI_ZEBBICHE_2023,
    INCROPERA_2007,
    NACA_1135,
    ROARK_2002,
    RP_1311_P1,
    SAUER_1947,
    SP_125,
    VENTERS_2019,
)
from rocket_engine.spec import BellNozzle, Structure

__all__ = [
    "CONTOUR_AREA_TOLERANCE",
    "C_STAR_TOLERANCE",
    "DISCHARGE_COEFFICIENT_RANGE",
    "INJECTOR_DP_FRACTION",
    "PLUG_TANGENCY_TOLERANCE_DEG",
    "THIN_WALL_RATIO",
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
            f"coolant outlet {a:.2f} bar vs chamber {b:.2f} bar (with an injector section, "
            "fuel_injection_pressure_available also checks the injector pressure drop)"
        ),
        measured=po.quantity,
        limit="> chamber pressure",
    )


def _channel_width(design: Design) -> Outcome:
    if "channel_count" not in design.card:
        return Outcome(passed=None, message="no cooling section on this design")
    layout = channel_widths(design)
    i = int(np.argmin(layout.width))
    w, x = layout.width[i] * 1e3, layout.x[i] * 1e3
    return Outcome(
        passed=w > 0.0,
        message=f"narrowest channel {w:.3g} mm at x = {x:.1f} mm (2 pi (r + t_w) / N - rib width)",
        measured=Q_(w, "mm"),
    )


def _channels_fit(design: Design) -> Outcome:
    if "channel_count" not in design.card:
        return Outcome(passed=None, message="no cooling section on this design")
    keys = ("channel_station_liner_thickness", "channel_station_height", "wall_thickness")
    tl, h, wt = (_value(design, k) for k in keys)
    assert tl is not None and h is not None and wt is not None
    # liner + height is linear between stations, so its maximum is at a station
    need = float((tl.quantity.m_as("mm") + h.quantity.m_as("mm")).max())
    wall = float(wt.quantity.m_as("mm"))
    return Outcome(
        passed=need < wall,
        message=(
            f"max liner + channel height {need:.3g} mm vs wall thickness {wall:.3g} mm "
            "(the rest is the outer closeout)"
        ),
        measured=Q_(need, "mm"),
    )


def _assembly_fit(design: Design) -> Outcome:
    if not has_assembly(design):
        return Outcome(passed=None, message="no assembly section on this design")
    try:
        lay = layout(design)
    except GeometryError as e:  # an upstream model failed; that failure is its own check
        # ...except varying stations: then no AM check can run, so the assembly fails here
        return Outcome(passed=False if VARYING_STATIONS in str(e) else None, message=str(e))
    name, worst = min(lay.clearances.items(), key=lambda kv: kv[1])
    bad = [k for k, v in lay.clearances.items() if v < 0]
    return Outcome(
        passed=not bad,
        message=(
            f"smallest clearance {worst:.3g} mm ({name})"
            + (f"; overlapping: {', '.join(bad)}" if bad else "")
            + f"; coolant ring / channel flow area {lay.ring_area_ratio:.3g} (no cited criterion)"
        ),
        measured=Q_(worst, "mm"),
    )


# The one rules file there is (user decision, Phase 6); the messages name its basis.
def _am_features(rules: str) -> Callable[[Design], Features | None]:
    """The layout's features when the spec's assembly names ``rules``, else None (N/A)."""

    def fn(design: Design) -> Features | None:
        asm = getattr(design.spec, "assembly", None)
        if asm is None or asm.manufacturing_rules != rules:
            return None
        try:
            return layout(design).features if has_assembly(design) else None
        except GeometryError:  # reported by assembly_features_fit
            return None

    return fn


def _correlation_validity(design: Design) -> Outcome:
    if skip := _no_cooling(design):
        return skip
    keys = {
        "cooling_correlation_range_segments": "outside the Gnielinski range",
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


# NASA SP-125 p. 128 ranges: rule-of-thumb injector pressure drop and discharge coefficient.
INJECTOR_DP_FRACTION = (0.15, 0.20)
DISCHARGE_COEFFICIENT_RANGE = (0.5, 0.92)
_SIDES = ("fuel", "oxidizer")


def _no_injector(design: Design) -> Outcome | None:
    if _value(design, "injection_momentum_ratio") is None:
        entry = design.card.get("injector")
        reason = entry.reason if isinstance(entry, NotComputed) else "injector not computed"
        return Outcome(passed=None, message=reason)
    return None


def _injector_computed(design: Design) -> Outcome:
    entry = design.card.get("injector")
    if isinstance(entry, NotComputed):
        return Outcome(
            passed=False if entry.reason.startswith(INJECTOR_FAILED) else None,
            message=entry.reason,
        )
    return Outcome(passed=True, message="injector sized")


def _side_values(design: Design, fmt: str, unit: str) -> dict[str, float]:
    out = {}
    for s in _SIDES:
        v = _value(design, fmt.format(s))
        assert v is not None
        out[s] = float(v.quantity.m_as(unit))
    return out


def _dp_fraction(design: Design) -> Outcome:
    if skip := _no_injector(design):
        return skip
    pc = _value(design, "chamber_pressure")
    assert pc is not None
    dp = _side_values(design, "{}_injector_pressure_drop", "bar")
    lo, hi = INJECTOR_DP_FRACTION
    frac = {s: dp[s] / float(pc.quantity.m_as("bar")) for s in _SIDES}
    return Outcome(
        passed=all(lo <= f <= hi for f in frac.values()),
        message="; ".join(f"{s} dp {dp[s]:.3g} bar = {frac[s]:.1%} of p_c" for s in _SIDES)
        + f" (SP-125 rule of thumb {lo:.0%}-{hi:.0%})",
    )


def _cd_range(design: Design) -> Outcome:
    if skip := _no_injector(design):
        return skip
    cd = _side_values(design, "{}_discharge_coefficient", "")
    lo, hi = DISCHARGE_COEFFICIENT_RANGE
    return Outcome(
        passed=all(lo <= c <= hi for c in cd.values()),
        message="; ".join(f"{s} Cd {cd[s]:.3g}" for s in _SIDES)
        + f" (SP-125 range {lo}-{hi}; printed elements of one design measured 0.661-0.962 "
        "across vendors against a machined 0.941, Venters et al. 2019 Table 4: water-flow "
        "the printed part)",
    )


def _choked(design: Design) -> Outcome:
    if skip := _no_injector(design):
        return skip
    ch = [s for s, v in _side_values(design, "{}_injector_choked", "").items() if v]
    return Outcome(
        passed=not ch,
        message=(
            f"choked orifice flow on the {' and '.join(ch)} side: mass flow no longer responds "
            "to chamber pressure"
            if ch
            else "neither side choked"
        ),
    )


def _fuel_pressure_available(design: Design) -> Outcome:
    if skip := _no_injector(design):
        return skip
    m = _value(design, "fuel_pressure_margin")
    if m is None:
        return Outcome(passed=None, message="fuel is not regeneratively cooled")
    bar = float(m.quantity.m_as("bar"))
    return Outcome(
        passed=bar >= 0.0,
        message=(
            f"coolant outlet minus fuel manifold pressure = {bar:+.2f} bar"
            + (" (dropped across a calibration orifice)" if bar >= 0 else ": the jacket is short")
        ),
        measured=m.quantity,
        limit=">= 0 bar",
    )


def _tank_budget(design: Design) -> Outcome:
    need = {s: _value(design, f"{s}_tank_pressure") for s in _SIDES}
    if any(v is None for v in need.values()):
        entry = design.card.get("feed")
        return Outcome(
            passed=None, message=entry.reason if isinstance(entry, NotComputed) else "no feed"
        )
    req = _side_values(design, "{}_tank_pressure", "bar")
    lim = _side_values(design, "{}_tank_pressure_limit", "bar")
    short = [s for s in _SIDES if req[s] > lim[s]]
    return Outcome(
        passed=not short,
        message="; ".join(f"{s} tank needs {req[s]:.2f} bar (limit {lim[s]:.2f})" for s in _SIDES)
        + (f": {' and '.join(short)} over the limit" if short else ""),
    )


def _no_structure(design: Design) -> Outcome | None:
    if _value(design, "liner_stress_profile") is None:
        entry = design.card.get("structure")
        reason = entry.reason if isinstance(entry, NotComputed) else "structure not computed"
        return Outcome(passed=None, message=reason)
    return None


def _structure_spec(design: Design) -> tuple[str, Structure] | None:
    nz = getattr(design.spec, "nozzle", None)
    c = nz.cooling if isinstance(nz, BellNozzle) else None
    return (c.material, c.structure) if c is not None and c.structure is not None else None


def _stress_margin(
    profile: str, what: str, yield_profile: str, temperature: Callable[[Design], np.ndarray]
) -> Callable[[Design], Outcome]:
    """Worst sigma x SF / yield(T) over the segments, yield at each segment's own temperature."""

    def fn(design: Design) -> Outcome:
        if skip := _no_structure(design):
            return skip
        sv, sfv = _value(design, profile), _value(design, "safety_factor")
        assert sv is not None and sfv is not None
        s = np.abs(sv.quantity.m_as("MPa"))
        sf = float(sfv.quantity.m_as(""))
        override = _value(design, "yield_strength")
        yv = override or _value(design, yield_profile)
        assert yv is not None
        sy = np.broadcast_to(yv.quantity.m_as("MPa"), s.shape)
        found = _structure_spec(design)
        assert found is not None
        src = "user yield strength" if override else f"{found[0]} yield at"
        ratio = s * sf / sy
        i = int(np.argmax(ratio))
        x = _value(design, "cooling_station_x")
        at = f" at x = {x.quantity.m_as('mm')[i]:.1f} mm" if x is not None else ""
        t = float(temperature(design)[i])
        worst = float(ratio[i])
        hint = ""
        if profile == "jacket_hoop_stress_profile" and worst > 1.0:
            # sigma = force / t_o, T_wc independent of t_o: the passing closeout scales by it.
            t_l, h, w = (
                _value(design, k)
                for k in ("liner_thickness_profile", "channel_height_profile", "wall_thickness")
            )
            assert t_l is not None and h is not None and w is not None
            lh = float(t_l.quantity.m_as("mm")[i] + h.quantity.m_as("mm")[i])
            need = (w.quantity.m_as("mm") - lh) * worst
            hint = f"; needs a closeout >= {need:.2f} mm (wall_thickness >= {lh + need:.2f} mm)"
        return Outcome(
            passed=worst <= 1.0,
            message=(
                f"worst {what}{at}: {s[i]:.1f} MPa x safety factor {sf:g} = {s[i] * sf:.1f} MPa "
                f"vs {src} {t:.0f} K: {sy[i]:.1f} MPa (ratio {worst:.3f}){hint}"
            ),
            measured=Q_(worst, ""),
            limit="<= 1 (stress x safety factor / yield at the segment temperature)",
        )

    return fn


def _wall_temperatures(design: Design) -> tuple[np.ndarray, np.ndarray] | None:
    twg, twc = (
        _value(design, k)
        for k in ("hot_wall_temperature_profile", "coolant_wall_temperature_profile")
    )
    if twg is None or twc is None:
        return None
    return np.asarray(twg.quantity.m_as("K")), np.asarray(twc.quantity.m_as("K"))


def _liner_mean_t(design: Design) -> np.ndarray:
    t = _wall_temperatures(design)
    assert t is not None
    return np.asarray(0.5 * (t[0] + t[1]))


def _coolant_wall_t(design: Design) -> np.ndarray:
    t = _wall_temperatures(design)
    assert t is not None
    return t[1]


def _allowable_temperature(design: Design) -> Outcome:
    """Every temperature the allowables are read at lies where they are defined."""
    found = _structure_spec(design)
    temps = _wall_temperatures(design)
    if found is None or temps is None:
        return _no_structure(design) or Outcome(passed=None, message="structure not computed")
    material, st = found
    twg, twc = temps
    mean = 0.5 * (twg + twc)
    bad: list[str] = []
    ok: list[str] = []
    if st.yield_strength_temperature is not None:
        tl = float(st.yield_strength_temperature.m_as("K"))
        (bad if mean.max() > tl else ok).append(
            f"max liner mean temperature {mean.max():.0f} K vs user yield strength given up to "
            f"{tl:.0f} K"
        )
    need = [("yield_strength", "liner mean", mean), ("yield_strength", "coolant-side wall", twc)]
    if st.yield_strength is not None:
        need = []
    if st.thermal_expansion is None:
        need += [
            ("thermal_strain", "gas-side wall", twg),
            ("thermal_strain", "coolant-side wall", twc),
        ]
    for prop, where, t in need:
        try:
            tab = load_material(material).table(prop)
        except MaterialError as exc:
            bad.append(f"{exc}; give the structure override in the spec")
            continue
        lo, hi = tab.temperature_k[0], tab.temperature_k[-1]
        msg = f"{where} {t.min():.0f}-{t.max():.0f} K vs {material} {prop} data {lo:.0f}-{hi:.0f} K"
        (bad if t.min() < lo or t.max() > hi else ok).append(msg)
    return Outcome(
        passed=not bad,
        message="; ".join([f"outside: {m}" for m in bad] + ok),
        measured=Q_(float(mean.max()), "K"),
        limit="inside the sourced range (or below the override temperature)",
    )


# Screening threshold, not a cited limit: thin-shell pR/t formulas lose accuracy as t/R grows;
# the common thin-wall rule of thumb (R/t >= 10) is used to flag it. A hit is a WARNING.
THIN_WALL_RATIO = 0.1


def _thin_wall(design: Design) -> Outcome:
    """Jacket only: the liner uses rib-span beam bending, not a pR/t formula."""
    if skip := _no_structure(design):
        return skip
    keys = (
        "cooling_wall_radius",
        "liner_thickness_profile",
        "channel_height_profile",
        "wall_thickness",
    )
    r, tw, hc, wt = (_value(design, k) for k in keys)
    assert r is not None and tw is not None and hc is not None and wt is not None
    rm, t, h, w = (
        r.quantity.m_as("m"),
        tw.quantity.m_as("m"),
        hc.quantity.m_as("m"),
        wt.quantity.m_as("m"),
    )
    jacket = float(((w - t - h) / (rm + t + h)).max())
    return Outcome(
        passed=jacket <= THIN_WALL_RATIO,
        message=f"max jacket t/R {jacket:.3f} (thin-wall screening bound {THIN_WALL_RATIO})",
    )


def _sauer_range(design: Design) -> Outcome:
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
    sp_inj = SP_125.model_copy(update={"locator": "pp. 128-129, eqs. (4-39)-(4-44)"})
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
                "rocket_engine.sauer_start_line_range",
                "Rounded throat: curvature ratio inside the range Sauer's solution was compared on",
                CheckCategory.SANITY,
                Severity.WARNING,
                _sauer_range,
                (SAUER_1947.model_copy(update={"locator": "p. 18 table"}),),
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
                "rocket_engine.assembly_features_fit",
                "Engine features (manifolds, injector holes, ports, bolts) do not overlap",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                _assembly_fit,
                (),
            ),
            *(
                c
                for name in list_rules()
                for c in manufacturing_checks(
                    load_rules(name), _am_features(name), f"rocket_engine.{name}"
                )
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
                "rocket_engine.injector_computed",
                "The injector sizing completes (single-phase orifice flow, supported propellants)",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                _injector_computed,
                (sp_inj,),
            ),
            Check(
                "rocket_engine.injector_pressure_drop_fraction",
                "Injector pressure drops inside the SP-125 rule of thumb (15-20 % of p_c)",
                CheckCategory.SANITY,
                Severity.WARNING,
                _dp_fraction,
                (sp_inj,),
            ),
            Check(
                "rocket_engine.injector_discharge_coefficient_range",
                "Discharge coefficients inside the SP-125 range (0.5-0.92)",
                CheckCategory.SANITY,
                Severity.WARNING,
                _cd_range,
                (sp_inj, VENTERS_2019),
            ),
            Check(
                "rocket_engine.injector_choked",
                "Injector orifices are not choked",
                CheckCategory.SANITY,
                Severity.WARNING,
                _choked,
                (SP_125.model_copy(update={"locator": "eq. (1-10) p. 5"}),),
            ),
            Check(
                "rocket_engine.fuel_injection_pressure_available",
                "Coolant leaves the jacket at or above the fuel manifold pressure",
                CheckCategory.MARGIN,
                Severity.ERROR,
                _fuel_pressure_available,
                (SP_125.model_copy(update={"locator": "eq. (4-44) p. 129; Table 3-3 p. 70"}),),
            ),
            Check(
                "rocket_engine.tank_pressure_budget",
                "Required tank pressures are within the user's tank pressure limits",
                CheckCategory.MARGIN,
                Severity.ERROR,
                _tank_budget,
                (SP_125.model_copy(update={"locator": "Table 3-3 p. 70"}),),
            ),
            Check(
                "rocket_engine.liner_stress_margin",
                "Liner rib-span bending + thermal stress x safety factor within the yield at "
                "each segment's liner mean temperature",
                CheckCategory.MARGIN,
                Severity.ERROR,
                _stress_margin(
                    "liner_stress_profile",
                    "liner rib-span + thermal stress",
                    "liner_yield_strength_profile",
                    _liner_mean_t,
                ),
                (ROARK_2002, SP_125.model_copy(update={"locator": "eq. (4-31) thermal term"})),
            ),
            Check(
                "rocket_engine.jacket_stress_margin",
                "Closeout hoop stress x safety factor within the yield at each segment's "
                "coolant-side wall temperature",
                CheckCategory.MARGIN,
                Severity.ERROR,
                _stress_margin(
                    "jacket_hoop_stress_profile",
                    "jacket hoop stress",
                    "closeout_yield_strength_profile",
                    _coolant_wall_t,
                ),
                (ROARK_2002.model_copy(update={"locator": "Table 13.1 case 1a"}),),
            ),
            Check(
                "rocket_engine.structural_allowable_temperature",
                "Wall temperatures inside the range of the yield and expansion data used",
                CheckCategory.MARGIN,
                Severity.ERROR,
                _allowable_temperature,
                (SP_125.model_copy(update={"locator": "Sample Calc 4-4 p. 111 (F_ty at T)"}),),
            ),
            Check(
                "rocket_engine.thin_wall_validity",
                "Jacket is thin enough for the pR/t hoop stress formula",
                CheckCategory.SANITY,
                Severity.WARNING,
                _thin_wall,
                (SP_125.model_copy(update={"locator": "eq. (4-31) p. 109"}),),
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
