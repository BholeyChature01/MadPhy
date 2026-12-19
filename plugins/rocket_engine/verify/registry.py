"""The rocket engine check registry, in the order the checks are reported."""

from __future__ import annotations

from madphy.core.units import Q_
from madphy.core.verification import (
    Check,
    CheckCategory,
    CheckRegistry,
    Severity,
    bounds_check,
    margin_check,
)
from madphy.manufacturing import list_rules, load_rules, manufacturing_checks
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
from rocket_engine.verify.assembly import am_features, assembly_fit
from rocket_engine.verify.cooling import (
    channel_width,
    channels_fit,
    cooling_computed,
    correlation_validity,
    outlet_pressure,
    temperature_margin,
)
from rocket_engine.verify.feed import fuel_pressure_available, tank_budget
from rocket_engine.verify.injector import cd_range, choked, dp_fraction, injector_computed
from rocket_engine.verify.nozzle import (
    contour_area,
    contour_valid,
    cylinder_positive,
    plug_streamline,
    sauer_range,
)
from rocket_engine.verify.performance import c_star_consistency
from rocket_engine.verify.structure import (
    allowable_temperature,
    coolant_wall_t,
    liner_mean_t,
    stress_margin,
    thin_wall,
)


def rocket_checks() -> CheckRegistry:
    rp = RP_1311_P1.at("eqs. (6.7), (6.11), (6.13)")
    moc = ALDO_ARGROW_1994.at("p. 332")
    sp_inj = SP_125.at("pp. 128-129, eqs. (4-39)-(4-44)")
    return CheckRegistry(
        [
            bounds_check(
                id="rocket_engine.exit_supersonic",
                value_key="exit_mach",
                lo=Q_(1.0, ""),
                hi=None,
                citations=(NACA_1135.at("eq. (80)"),),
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
                citations=(RP_1311_P1.at("ch. 6"),),
                description="Adiabatic combustion: chamber temperature above the fuel's",
            ),
            margin_check(
                id="rocket_engine.tc_above_oxidizer_temperature",
                value_key="chamber_temperature",
                limit="oxidizer_temperature",
                kind="min",
                citations=(RP_1311_P1.at("ch. 6"),),
                description="Adiabatic combustion: chamber temperature above the oxidizer's",
            ),
            Check(
                "rocket_engine.nozzle_contour_valid",
                "Nozzle wall contour is a valid profile (x increasing, r > 0)",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                contour_valid,
                (moc,),
            ),
            Check(
                "rocket_engine.sauer_start_line_range",
                "Rounded throat: curvature ratio inside the range Sauer's solution was compared on",
                CheckCategory.SANITY,
                Severity.WARNING,
                sauer_range,
                (SAUER_1947.at("p. 18 table"),),
            ),
            Check(
                "rocket_engine.nozzle_contour_mass_conservation",
                "Contour exit area matches the sized exit area (mass conservation)",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                contour_area,
                (moc, NACA_1135.at("eq. (80)")),
            ),
            Check(
                "rocket_engine.chamber_cylinder_positive",
                "Chamber inputs (L*, contraction ratio, convergent angle) leave a cylinder > 0",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                cylinder_positive,
                (SP_125.at("p. 88, eq. (4-5), Fig. 4-9"),),
            ),
            Check(
                "rocket_engine.plug_wall_is_streamline",
                "Aerospike plug wall (placed by mass conservation) follows the local flow",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                plug_streamline,
                (ELHIRTSI_ZEBBICHE_2023.at("sec. 2.2"),),
            ),
            Check(
                "rocket_engine.cooling_computed",
                "The cooling march completes (coolant stays single-phase, pressure stays > 0)",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                cooling_computed,
                (SP_125.at("pp. 105-106, Fig. 4-27"),),
            ),
            Check(
                "rocket_engine.hot_wall_temperature_margin",
                "Gas-side wall temperature stays below the user's allowable",
                CheckCategory.MARGIN,
                Severity.ERROR,
                temperature_margin(
                    "max_hot_wall_temperature", "hot_wall_temperature_limit", "gas-side wall T"
                ),
                (SP_125.at("eq. (4-13), p. 100"),),
            ),
            Check(
                "rocket_engine.coolant_wall_temperature_margin",
                "Coolant-side wall below the user's limit and below boiling (subcritical coolant)",
                CheckCategory.MARGIN,
                Severity.ERROR,
                temperature_margin(
                    "max_coolant_wall_temperature",
                    "coolant_wall_temperature_limit",
                    "coolant-side wall T",
                ),
                (SP_125.at("pp. 105-106, Fig. 4-27"),),
            ),
            Check(
                "rocket_engine.coolant_outlet_pressure",
                "Coolant leaves the channels above chamber pressure",
                CheckCategory.MARGIN,
                Severity.ERROR,
                outlet_pressure,
                (COLEBROOK_1939,),
            ),
            Check(
                "rocket_engine.channel_width_positive",
                "Cooling channels have a positive width at the throat",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                channel_width,
                (),
            ),
            Check(
                "rocket_engine.channels_fit_wall",
                "Liner plus channel height fits inside the wall thickness",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                channels_fit,
                (),
            ),
            Check(
                "rocket_engine.assembly_features_fit",
                "Engine features (manifolds, injector holes, ports, bolts) do not overlap",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                assembly_fit,
                (),
            ),
            *(
                c
                for name in list_rules()
                for c in manufacturing_checks(
                    load_rules(name), am_features(name), f"rocket_engine.{name}"
                )
            ),
            Check(
                "rocket_engine.cooling_correlation_validity",
                "Every cooling segment is inside the correlation and material-table ranges",
                CheckCategory.SANITY,
                Severity.WARNING,
                correlation_validity,
                (INCROPERA_2007.at("eq. 8.60; locator unchecked"),),
            ),
            Check(
                "rocket_engine.injector_computed",
                "The injector sizing completes (single-phase orifice flow, supported propellants)",
                CheckCategory.CONSISTENCY,
                Severity.ERROR,
                injector_computed,
                (sp_inj,),
            ),
            Check(
                "rocket_engine.injector_pressure_drop_fraction",
                "Injector pressure drops inside the SP-125 rule of thumb (15-20 % of p_c)",
                CheckCategory.SANITY,
                Severity.WARNING,
                dp_fraction,
                (sp_inj,),
            ),
            Check(
                "rocket_engine.injector_discharge_coefficient_range",
                "Discharge coefficients inside the SP-125 range (0.5-0.92)",
                CheckCategory.SANITY,
                Severity.WARNING,
                cd_range,
                (sp_inj, VENTERS_2019),
            ),
            Check(
                "rocket_engine.injector_choked",
                "Injector orifices are not choked",
                CheckCategory.SANITY,
                Severity.WARNING,
                choked,
                (SP_125.at("eq. (1-10) p. 5"),),
            ),
            Check(
                "rocket_engine.fuel_injection_pressure_available",
                "Coolant leaves the jacket at or above the fuel manifold pressure",
                CheckCategory.MARGIN,
                Severity.ERROR,
                fuel_pressure_available,
                (SP_125.at("eq. (4-44) p. 129; Table 3-3 p. 70"),),
            ),
            Check(
                "rocket_engine.tank_pressure_budget",
                "Required tank pressures are within the user's tank pressure limits",
                CheckCategory.MARGIN,
                Severity.ERROR,
                tank_budget,
                (SP_125.at("Table 3-3 p. 70"),),
            ),
            Check(
                "rocket_engine.liner_stress_margin",
                "Liner rib-span bending + thermal stress x safety factor within the yield at "
                "each segment's liner mean temperature",
                CheckCategory.MARGIN,
                Severity.ERROR,
                stress_margin(
                    "liner_stress_profile",
                    "liner rib-span + thermal stress",
                    "liner_yield_strength_profile",
                    liner_mean_t,
                ),
                (ROARK_2002, SP_125.at("eq. (4-31) thermal term")),
            ),
            Check(
                "rocket_engine.jacket_stress_margin",
                "Closeout hoop stress x safety factor within the yield at each segment's "
                "coolant-side wall temperature",
                CheckCategory.MARGIN,
                Severity.ERROR,
                stress_margin(
                    "jacket_hoop_stress_profile",
                    "jacket hoop stress",
                    "closeout_yield_strength_profile",
                    coolant_wall_t,
                ),
                (ROARK_2002.at("Table 13.1 case 1a"),),
            ),
            Check(
                "rocket_engine.structural_allowable_temperature",
                "Wall temperatures inside the range of the yield and expansion data used",
                CheckCategory.MARGIN,
                Severity.ERROR,
                allowable_temperature,
                (SP_125.at("Sample Calc 4-4 p. 111 (F_ty at T)"),),
            ),
            Check(
                "rocket_engine.thin_wall_validity",
                "Jacket is thin enough for the pR/t hoop stress formula",
                CheckCategory.SANITY,
                Severity.WARNING,
                thin_wall,
                (SP_125.at("eq. (4-31) p. 109"),),
            ),
            Check(
                "rocket_engine.c_star_ideal_gas_consistency",
                "CEA c* agrees with the ideal-gas c* from CEA's chamber gamma, M and T_c",
                CheckCategory.CONSISTENCY,
                Severity.WARNING,
                c_star_consistency,
                (rp, NACA_1135.at("eqs. (43)-(45)")),
            ),
        ]
    )
