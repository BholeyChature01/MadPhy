"""Checks run on every rocket engine design (CLAUDE.md §9 sanity bounds and consistency)."""

from __future__ import annotations

from madphy.core.design import Design
from madphy.core.provenance import NotComputed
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
from rocket_engine.references import NACA_1135, RP_1311_P1

__all__ = ["C_STAR_TOLERANCE", "rocket_checks"]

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


def rocket_checks() -> CheckRegistry:
    rp = RP_1311_P1.model_copy(update={"locator": "eqs. (6.7), (6.11), (6.13)"})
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
                "rocket_engine.c_star_ideal_gas_consistency",
                "CEA c* agrees with the ideal-gas c* from CEA's chamber gamma, M and T_c",
                CheckCategory.CONSISTENCY,
                Severity.WARNING,
                _c_star_consistency,
                (rp, NACA_1135.model_copy(update={"locator": "eqs. (43)-(45)"})),
            ),
        ]
    )
