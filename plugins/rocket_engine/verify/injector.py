"""Injector checks: pressure drop fraction, discharge coefficient and choking."""

from __future__ import annotations

from madphy.core.design import Design
from madphy.core.provenance import NotComputed
from madphy.core.verification import (
    Outcome,
)
from rocket_engine.injector import INJECTOR_FAILED
from rocket_engine.verify.common import skipped, value

INJECTOR_DP_FRACTION = (0.15, 0.20)


DISCHARGE_COEFFICIENT_RANGE = (0.5, 0.92)


SIDES = ("fuel", "oxidizer")


def injector_computed(design: Design) -> Outcome:
    entry = design.card.get("injector")
    if isinstance(entry, NotComputed):
        return Outcome(
            passed=False if entry.reason.startswith(INJECTOR_FAILED) else None,
            message=entry.reason,
        )
    return Outcome(passed=True, message="injector sized")


def side_values(design: Design, fmt: str, unit: str) -> dict[str, float]:
    out = {}
    for s in SIDES:
        v = value(design, fmt.format(s))
        assert v is not None
        out[s] = float(v.quantity.m_as(unit))
    return out


def dp_fraction(design: Design) -> Outcome:
    if skip := skipped(design, "injection_momentum_ratio", "injector"):
        return skip
    pc = value(design, "chamber_pressure")
    assert pc is not None
    dp = side_values(design, "{}_injector_pressure_drop", "bar")
    lo, hi = INJECTOR_DP_FRACTION
    frac = {s: dp[s] / float(pc.quantity.m_as("bar")) for s in SIDES}
    return Outcome(
        passed=all(lo <= f <= hi for f in frac.values()),
        message="; ".join(f"{s} dp {dp[s]:.3g} bar = {frac[s]:.1%} of p_c" for s in SIDES)
        + f" (SP-125 rule of thumb {lo:.0%}-{hi:.0%})",
    )


def cd_range(design: Design) -> Outcome:
    if skip := skipped(design, "injection_momentum_ratio", "injector"):
        return skip
    cd = side_values(design, "{}_discharge_coefficient", "")
    lo, hi = DISCHARGE_COEFFICIENT_RANGE
    return Outcome(
        passed=all(lo <= c <= hi for c in cd.values()),
        message="; ".join(f"{s} Cd {cd[s]:.3g}" for s in SIDES)
        + f" (SP-125 range {lo}-{hi}; printed elements of one design measured 0.661-0.962 "
        "across vendors against a machined 0.941, Venters et al. 2019 Table 4: water-flow "
        "the printed part)",
    )


def choked(design: Design) -> Outcome:
    if skip := skipped(design, "injection_momentum_ratio", "injector"):
        return skip
    ch = [s for s, v in side_values(design, "{}_injector_choked", "").items() if v]
    return Outcome(
        passed=not ch,
        message=(
            f"choked orifice flow on the {' and '.join(ch)} side: mass flow no longer responds "
            "to chamber pressure"
            if ch
            else "neither side choked"
        ),
    )
