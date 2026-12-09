"""Liquid rocket engine plugin: spec -> ideal (L0/L1) performance, sizing and nozzle contour.

CEA thermochemistry (L1), ideal nozzle relations (L0), the nozzle designer chosen by
``spec.nozzle.type`` (L0 method of characteristics) and, for a bell with a ``cooling`` section,
the regenerative-cooling march (L1, ``rocket_engine.cooling``). No performance losses. Results
are T0 foundations (CLAUDE.md §2).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

from madphy.core.design import Design
from madphy.core.provenance import ModelInfo, Value, get_model_info
from madphy.core.spec import SpecBase
from madphy.core.units import Q_
from madphy.core.verification import CheckRegistry
from rocket_engine.cfd import compare_case, export_case
from rocket_engine.cooling import COOLING_MODELS, TRANSPORT_MODELS, design_cooling
from rocket_engine.feed import MODELS as FEED_MODELS
from rocket_engine.feed import design_feed
from rocket_engine.gasdyn import nozzle_ideal as nz
from rocket_engine.geometry import engine_parts
from rocket_engine.geometry.layout import design_assembly
from rocket_engine.injector import MODELS as INJECTOR_MODELS
from rocket_engine.injector import design_injector
from rocket_engine.nozzle import DESIGNERS, NozzleInputs
from rocket_engine.nozzle.aerospike import AEROSPIKE_MODELS, TRUNCATION_MODELS
from rocket_engine.nozzle.bell import BELL_MODELS
from rocket_engine.spec import BellNozzle, ExitPressure, RocketEngineSpec
from rocket_engine.structure import MODELS as STRUCTURE_MODELS
from rocket_engine.structure import design_structure
from rocket_engine.thermochem import cea_rocket as cr
from rocket_engine.verify.checks import rocket_checks

__all__ = ["PLUGIN", "RocketEnginePlugin"]

_CURVE_POINTS = 21  # display resolution of performance-vs-ambient curves, not physics

_CEA_OUTPUTS = (
    cr.CHAMBER_TEMPERATURE,
    cr.CHAMBER_GAMMA,
    cr.THROAT_GAMMA,
    cr.CHAMBER_MOLAR_MASS,
    cr.CHARACTERISTIC_VELOCITY,
    cr.VACUUM_SPECIFIC_IMPULSE,
    cr.AREA_RATIO,
    cr.EXIT_PRESSURE,
    cr.EXIT_MACH,
)
_L0_MODELS = (
    nz.characteristic_velocity_ideal,
    nz.thrust_coefficient_max,
    nz.thrust_coefficient_at_ambient,
    nz.specific_impulse,
    nz.throat_area,
    nz.mass_flow,
    nz.fuel_mass_flow,
    nz.oxidizer_mass_flow,
    nz.exit_area,
)


class RocketEnginePlugin:
    name = "rocket_engine"
    spec_model: type[SpecBase] = RocketEngineSpec
    # design -> list[RevolvedPart] (madphy.geometry.parts); built by madphy.geometry.build
    geometry_builder: Callable[..., Any] | None = staticmethod(engine_parts)
    export_targets: Sequence[str] = ("su2",)
    # Phase 7 (optional plugin hooks, read by ``madphy cfd``)
    cfd_export = staticmethod(export_case)
    cfd_compare = staticmethod(compare_case)
    # ADR-0005: CEA outputs the AI's hand calculation may start from (it cannot do equilibrium
    # chemistry by hand); every other computed value it must work out itself.
    ai_givens: Sequence[str] = (
        "chamber_temperature",
        "chamber_gamma",
        "chamber_molar_mass",
        "throat_gamma",
    )
    # Card entries shown first in the desktop app's overview (missing ones are skipped).
    headline: Sequence[str] = (
        "thrust",
        "specific_impulse",
        "vacuum_specific_impulse",
        "characteristic_velocity",
        "chamber_pressure",
        "chamber_temperature",
        "mass_flow",
        "mixture_ratio",
        "area_ratio",
        "throat_radius",
        "exit_radius",
        "engine_length",
        "max_hot_wall_temperature",
        "coolant_pressure_drop",
    )

    def design(self, spec: SpecBase) -> Design:
        assert isinstance(spec, RocketEngineSpec)
        d = Design.start(self.name, spec)
        g = d.graph
        given = spec.model_fields_set

        def put(key: str, value: Value) -> Value:
            d.put(key, value)
            return value

        prop = spec.propellants
        tf = put("fuel_temperature", g.spec_input("fuel_temperature", prop.fuel.temperature))
        to = put(
            "oxidizer_temperature", g.spec_input("oxidizer_temperature", prop.oxidizer.temperature)
        )
        mr = put("mixture_ratio", g.spec_input("mixture_ratio", Q_(spec.mixture_ratio, "")))
        pc = put("chamber_pressure", g.spec_input("chamber_pressure", spec.chamber_pressure))
        thrust = put("thrust", g.spec_input("thrust", spec.thrust))
        pa = put(
            "ambient_pressure",
            g.spec_input(
                "ambient_pressure", spec.ambient_pressure, defaulted="ambient_pressure" not in given
            ),
        )
        ex = spec.expansion
        if isinstance(ex, ExitPressure):
            exit_key, mode = "exit_pressure", "at_exit_pressure"
            exit_value = put(exit_key, g.spec_input(exit_key, ex.exit_pressure))
        else:
            exit_key, mode = "area_ratio", "at_area_ratio"
            exit_value = put(exit_key, g.spec_input(exit_key, Q_(ex.area_ratio, "")))

        cea_args: dict[str, Any] = {
            "fuel_temperature": tf,
            "oxidizer_temperature": to,
            "mixture_ratio": mr,
            "chamber_pressure": pc,
            exit_key: exit_value,
            "fuel": prop.fuel.name,
            "oxidizer": prop.oxidizer.name,
            "chemistry": spec.chemistry,
        }
        cea: dict[str, Value] = {}
        for out in _CEA_OUTPUTS:
            if out.key != exit_key:  # the given exit quantity is already on the card
                cea[out.key] = put(out.key, g.evaluate(getattr(out, mode), **cea_args))
        eps = cea.get("area_ratio", exit_value)
        cstar = cea["characteristic_velocity"]

        put(
            "characteristic_velocity_ideal",
            g.evaluate(
                nz.characteristic_velocity_ideal,
                gamma=cea["chamber_gamma"],
                molar_mass=cea["chamber_molar_mass"],
                chamber_temperature=cea["chamber_temperature"],
            ),
        )
        put(
            "thrust_coefficient_max",
            g.evaluate(nz.thrust_coefficient_max, gamma=cea["chamber_gamma"]),
        )
        cf = put(
            "thrust_coefficient",
            g.evaluate(
                nz.thrust_coefficient_at_ambient,
                vacuum_specific_impulse=cea["vacuum_specific_impulse"],
                characteristic_velocity=cstar,
                area_ratio=eps,
                ambient_pressure=pa,
                chamber_pressure=pc,
            ),
        )
        put(
            "specific_impulse",
            g.evaluate(nz.specific_impulse, thrust_coefficient=cf, characteristic_velocity=cstar),
        )
        at = put(
            "throat_area",
            g.evaluate(nz.throat_area, thrust=thrust, thrust_coefficient=cf, chamber_pressure=pc),
        )
        md = put(
            "mass_flow",
            g.evaluate(
                nz.mass_flow, chamber_pressure=pc, throat_area=at, characteristic_velocity=cstar
            ),
        )
        put("fuel_mass_flow", g.evaluate(nz.fuel_mass_flow, mass_flow=md, mixture_ratio=mr))
        put("oxidizer_mass_flow", g.evaluate(nz.oxidizer_mass_flow, mass_flow=md, mixture_ratio=mr))
        put("exit_area", g.evaluate(nz.exit_area, throat_area=at, area_ratio=eps))

        pa_max = max(spec.ambient_pressure.m_as("Pa"), Q_(1.0, "atm").m_as("Pa"))
        grid = put(
            "ambient_pressure_grid",
            g.setting(
                "ambient_pressure_grid",
                Q_(np.linspace(0.0, pa_max, _CURVE_POINTS), "Pa"),
                note="evaluation grid for performance curves: vacuum to max(design ambient, 1 atm)",
            ),
        )
        DESIGNERS[spec.nozzle.type](
            d,
            NozzleInputs(
                throat_area=at,
                area_ratio=eps,
                throat_gamma=cea["throat_gamma"],
                vacuum_specific_impulse=cea["vacuum_specific_impulse"],
                characteristic_velocity=cstar,
                chamber_pressure=pc,
                ambient_pressure_grid=grid,
            ),
            spec.nozzle,
        )
        if isinstance(spec.nozzle, BellNozzle):
            design_cooling(d, spec.nozzle.cooling, cea_args)
        else:
            d.not_computed("cooling", "regenerative cooling is modelled for bell nozzles only")
        design_injector(d, spec, cea_args)
        design_feed(d, spec)
        design_structure(d, spec)
        design_assembly(d, spec)
        d.assumptions += [
            "ideal performance: no combustion, divergence or boundary-layer losses (L0/L1)",
            "infinite-area combustor; thrust and Isp at the design ambient pressure",
            "tier: T0 (published-case benchmarks reproduced for the bell and a planar plug); "
            "no comparison with test data yet",
        ]
        return d

    def models(self) -> Sequence[ModelInfo]:
        cea_models = [m.info for o in _CEA_OUTPUTS for m in (o.at_area_ratio, o.at_exit_pressure)]
        extra = [
            *TRANSPORT_MODELS.values(),
            *COOLING_MODELS.values(),
            *BELL_MODELS.values(),
            *AEROSPIKE_MODELS.values(),
            *TRUNCATION_MODELS.values(),
            *INJECTOR_MODELS,
            *FEED_MODELS,
            *STRUCTURE_MODELS,
        ]
        return [*cea_models, *(get_model_info(m) for m in (*_L0_MODELS, *extra))]

    def checks(self) -> CheckRegistry:
        return rocket_checks()


PLUGIN = RocketEnginePlugin()
