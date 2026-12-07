"""Rocket thermochemistry from NASA CEA (the ``cea`` package, ADR-0004).

One CEA rocket problem (infinite-area combustor, assigned chamber pressure, one exit point)
yields several outputs. Each output is exposed as two ``@model`` functions, one per way of
fixing the exit: ``at_area_ratio`` (CEA ``supar``) and ``at_exit_pressure`` (CEA ``pi/p``).
They share one cached solve, so asking for several outputs runs CEA once.

Method: Gordon & McBride, NASA RP-1311 Part I (1994) ch. 2 and 6 (Gibbs-energy minimisation,
rocket performance). Data: thermo database shipped with ``cea`` (NASA TP-2002-211556).
Verified against RP-1311 Part II Example 8 in ``tests/benchmarks/test_cea_rp1311.py``.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import numpy as np
from scipy.optimize import brentq

from madphy.core.errors import MadPhyError
from madphy.core.provenance import Fidelity, ModelFunction, Source, model
from madphy.core.units import Q_, Quantity
from rocket_engine.references import RP_1311_P1, TP_2002_211556

__all__ = [
    "AREA_RATIO",
    "CHAMBER_CP_FROZEN",
    "CHAMBER_GAMMA",
    "CHAMBER_MOLAR_MASS",
    "CHAMBER_PRANDTL_FROZEN",
    "CHAMBER_TEMPERATURE",
    "CHAMBER_VISCOSITY",
    "CHARACTERISTIC_VELOCITY",
    "CHEMISTRY",
    "EXIT_MACH",
    "EXIT_PRESSURE",
    "INJECTOR_END_PRESSURE",
    "THROAT_GAMMA",
    "VACUUM_SPECIFIC_IMPULSE",
    "CeaOutput",
    "ThermochemistryError",
]


# cea 3.3.4 ships a .pyi stub with syntax errors that mypy always parses; import it untyped.
cea: Any = importlib.import_module("cea")


class ThermochemistryError(MadPhyError):
    """CEA could not solve the problem (unknown species, no convergence, bad state)."""


# "frozen_*": composition frozen from the chamber (CEA nfz = 1) or from the throat (nfz = 2).
CHEMISTRY = {"equilibrium": None, "frozen_chamber": 1, "frozen_throat": 2}

_ASSUMPTIONS = (
    "infinite-area combustor (IAC), adiabatic combustion at assigned chamber pressure",
    "one-dimensional, isentropic, steady expansion; ideal-gas products",
    "chemistry per the 'chemistry' option (equilibrium, or frozen from chamber or throat)",
    "no losses (divergence, boundary layer, finite-rate kinetics, combustion efficiency)",
)
_COMMON_INPUTS = {
    "fuel_temperature": "[temperature]",
    "oxidizer_temperature": "[temperature]",
    "mixture_ratio": "[]",
    "chamber_pressure": "[pressure]",
}
_OPTIONS = ("fuel", "oxidizer", "chemistry")


@lru_cache(maxsize=256)
def _solve(
    fuel: str,
    oxidizer: str,
    t_fuel_k: float,
    t_ox_k: float,
    of_ratio: float,
    pc_bar: float,
    area_ratio: float | None,
    pe_bar: float | None,
    chemistry: str,
) -> dict[str, float]:
    if chemistry not in CHEMISTRY:
        raise ValueError(f"chemistry must be one of {sorted(CHEMISTRY)}, got {chemistry!r}")
    names = [fuel, oxidizer]
    try:
        reac = cea.Mixture(names)
        prod = cea.Mixture(names, products_from_reactants=True)
        solver = cea.RocketSolver(prod, reactants=reac)
        sol = cea.RocketSolution(solver)
        weights = reac.of_ratio_to_weights(np.array([0.0, 1.0]), np.array([1.0, 0.0]), of_ratio)
        hc = reac.calc_property(cea.ENTHALPY, weights, np.array([t_fuel_k, t_ox_k])) / cea.R
        solver.solve(
            sol,
            weights,
            pc_bar,
            None if pe_bar is None else [pc_bar / pe_bar],
            supar=None if area_ratio is None else [area_ratio],
            hc=hc,
            iac=True,
            n_frz=CHEMISTRY[chemistry],
        )
    except RuntimeError as exc:
        raise ThermochemistryError(
            f"CEA failed for fuel {fuel!r} / oxidizer {oxidizer!r}: {exc}"
        ) from exc
    if not sol.converged:
        raise ThermochemistryError(
            f"CEA did not converge for {fuel}/{oxidizer}, O/F {of_ratio}, pc {pc_bar} bar"
        )
    return {  # index 0 = chamber, 1 = throat (iac), -1 = the single assigned exit point
        "chamber_temperature": float(sol.T[0]),
        "chamber_gamma": float(sol.gamma_s[0]),
        "throat_gamma": float(sol.gamma_s[1]),
        "chamber_molar_mass": float(sol.MW[0]),
        "characteristic_velocity": float(sol.c_star[0]),
        "vacuum_specific_impulse": float(sol.Isp_vacuum[-1]),
        "area_ratio": float(sol.ae_at[-1]),
        "exit_pressure": float(sol.P[-1]),
        "exit_mach": float(sol.Mach[-1]),
    }


def _f(q: Quantity, unit: str) -> float:
    return float(q.m_as(unit))


@dataclass(frozen=True)
class CeaOutput:
    """One CEA output, as a model per way of fixing the nozzle exit."""

    key: str
    at_area_ratio: ModelFunction[Any]
    at_exit_pressure: ModelFunction[Any]


def _output(key: str, dim: str, unit: str, what: str) -> CeaOutput:
    def at_area_ratio(
        fuel_temperature: Quantity,
        oxidizer_temperature: Quantity,
        mixture_ratio: Quantity,
        chamber_pressure: Quantity,
        area_ratio: Quantity,
        fuel: str,
        oxidizer: str,
        chemistry: str,
    ) -> Quantity:
        r = _solve(
            fuel, oxidizer, _f(fuel_temperature, "K"), _f(oxidizer_temperature, "K"),
            _f(mixture_ratio, ""), _f(chamber_pressure, "bar"), _f(area_ratio, ""), None, chemistry,
        )  # fmt: skip
        return Q_(r[key], unit)

    def at_exit_pressure(
        fuel_temperature: Quantity,
        oxidizer_temperature: Quantity,
        mixture_ratio: Quantity,
        chamber_pressure: Quantity,
        exit_pressure: Quantity,
        fuel: str,
        oxidizer: str,
        chemistry: str,
    ) -> Quantity:
        r = _solve(
            fuel, oxidizer, _f(fuel_temperature, "K"), _f(oxidizer_temperature, "K"),
            _f(mixture_ratio, ""), _f(chamber_pressure, "bar"), None, _f(exit_pressure, "bar"),
            chemistry,
        )  # fmt: skip
        return Q_(r[key], unit)

    models: list[ModelFunction[Any]] = []
    for fn, exit_input in ((at_area_ratio, "area_ratio"), (at_exit_pressure, "exit_pressure")):
        fn.__qualname__ = fn.__name__ = f"cea_{key}_{fn.__name__}"
        decorate = model(
            source=Source.from_library(
                "cea",
                function=f"RocketSolver: {what}",
                citations=(RP_1311_P1.model_copy(update={"locator": "ch. 6"}), TP_2002_211556),
            ),
            fidelity=Fidelity.L1,
            inputs={
                **_COMMON_INPUTS,
                exit_input: "[]" if exit_input == "area_ratio" else "[pressure]",
            },
            options=_OPTIONS,
            output=dim,
            assumptions=_ASSUMPTIONS,
        )
        models.append(decorate(fn))
    return CeaOutput(key, models[0], models[1])


CHAMBER_TEMPERATURE = _output("chamber_temperature", "[temperature]", "K", "chamber temperature")
CHAMBER_GAMMA = _output("chamber_gamma", "[]", "", "chamber isentropic exponent gamma_s")
THROAT_GAMMA = _output("throat_gamma", "[]", "", "throat isentropic exponent gamma_s")
CHAMBER_MOLAR_MASS = _output(
    "chamber_molar_mass", "[mass] / [substance]", "g/mol", "chamber molecular weight"
)
CHARACTERISTIC_VELOCITY = _output("characteristic_velocity", "[velocity]", "m/s", "c*")
VACUUM_SPECIFIC_IMPULSE = _output(
    "vacuum_specific_impulse", "[velocity]", "m/s", "vacuum specific impulse at the exit"
)
AREA_RATIO = _output("area_ratio", "[]", "", "exit area ratio Ae/At")
EXIT_PRESSURE = _output("exit_pressure", "[pressure]", "bar", "exit static pressure")
EXIT_MACH = _output("exit_mach", "[]", "", "exit Mach number")


@lru_cache(maxsize=64)
def _chamber_transport(
    fuel: str, oxidizer: str, t_fuel_k: float, t_ox_k: float, of_ratio: float, pc_bar: float
) -> tuple[float, float, float]:
    """Chamber (IAC, equilibrium) transport properties: viscosity Pa s, frozen cp J/(kg K), Pr.

    A separate solve: cea 3.3.4 returns NaN performance for frozen chemistry when transport is
    on, so the performance solve above keeps it off. Chamber state does not depend on the exit.
    """
    try:
        reac = cea.Mixture([fuel, oxidizer])
        prod = cea.Mixture([fuel, oxidizer], products_from_reactants=True)
        solver = cea.RocketSolver(prod, reactants=reac, transport=True)
        sol = cea.RocketSolution(solver)
        weights = reac.of_ratio_to_weights(np.array([0.0, 1.0]), np.array([1.0, 0.0]), of_ratio)
        hc = reac.calc_property(cea.ENTHALPY, weights, np.array([t_fuel_k, t_ox_k])) / cea.R
        solver.solve(sol, weights, pc_bar, [2.0], hc=hc, iac=True)
    except RuntimeError as exc:
        raise ThermochemistryError(f"CEA transport failed for {fuel}/{oxidizer}: {exc}") from exc
    out = (float(sol.viscosity[0]) * 1e-4, float(sol.cp_fr[0]) * 1e3, float(sol.Pr_fr[0]))
    if not sol.converged or not all(np.isfinite(out)) or min(out) <= 0.0:
        raise ThermochemistryError(
            f"CEA gave no chamber transport properties for {fuel}/{oxidizer}"
        )
    return out


def _transport_model(index: int, key: str, dim: str, unit: str, what: str) -> ModelFunction[Any]:
    def fn(
        fuel_temperature: Quantity,
        oxidizer_temperature: Quantity,
        mixture_ratio: Quantity,
        chamber_pressure: Quantity,
        fuel: str,
        oxidizer: str,
    ) -> Quantity:
        r = _chamber_transport(
            fuel, oxidizer, _f(fuel_temperature, "K"), _f(oxidizer_temperature, "K"),
            _f(mixture_ratio, ""), _f(chamber_pressure, "bar"),
        )  # fmt: skip
        return Q_(r[index], unit)

    fn.__qualname__ = fn.__name__ = f"cea_{key}"
    return model(
        source=Source.from_library(
            "cea",
            function=f"RocketSolver(transport=True): {what}",
            citations=(RP_1311_P1.model_copy(update={"locator": "ch. 5"}), TP_2002_211556),
        ),
        fidelity=Fidelity.L1,
        inputs=_COMMON_INPUTS,
        options=("fuel", "oxidizer"),
        output=dim,
        assumptions=(
            "chamber (infinite-area combustor) state, equilibrium composition",
            "frozen-composition cp and Prandtl number (no reaction contribution)",
        ),
    )(fn)


# Chamber transport properties (cea reports viscosity in millipoise, cp in kJ/(kg K)).
CHAMBER_VISCOSITY = _transport_model(
    0, "chamber_viscosity", "[mass] / [length] / [time]", "Pa*s", "chamber gas viscosity"
)
CHAMBER_CP_FROZEN = _transport_model(
    1, "chamber_cp_frozen", "[energy] / [mass] / [temperature]", "J/(kg*K)",
    "chamber frozen-composition specific heat",
)  # fmt: skip
CHAMBER_PRANDTL_FROZEN = _transport_model(
    2, "chamber_prandtl_frozen", "[]", "", "chamber frozen-composition Prandtl number"
)


def _fac_inf_pressure(
    fuel: str, oxidizer: str, t_fuel_k: float, t_ox_k: float, of_ratio: float,
    p_inj_bar: float, contraction_ratio: float,
) -> float:  # fmt: skip
    """FAC solve at injector pressure p_inj; returns the 'infinite-area' point pressure, bar.

    cea point order for FAC: 0 injector, 1 infinite-area (RP-1311 Fig. 6.1(a)), 2 combustor end.
    """
    try:
        reac = cea.Mixture([fuel, oxidizer])
        prod = cea.Mixture([fuel, oxidizer], products_from_reactants=True)
        solver = cea.RocketSolver(prod, reactants=reac)
        sol = cea.RocketSolution(solver)
        weights = reac.of_ratio_to_weights(np.array([0.0, 1.0]), np.array([1.0, 0.0]), of_ratio)
        hc = reac.calc_property(cea.ENTHALPY, weights, np.array([t_fuel_k, t_ox_k])) / cea.R
        solver.solve(sol, weights, p_inj_bar, [2.0], hc=hc, iac=False, ac_at=contraction_ratio)
    except RuntimeError as exc:
        raise ThermochemistryError(f"CEA FAC failed for {fuel}/{oxidizer}: {exc}") from exc
    if not sol.converged or not np.isfinite(sol.P[1]):
        raise ThermochemistryError(f"CEA FAC did not converge for {fuel}/{oxidizer}")
    return float(sol.P[1])


@lru_cache(maxsize=64)
def _injector_end_pressure(
    fuel: str, oxidizer: str, t_fuel_k: float, t_ox_k: float, of_ratio: float,
    pc_bar: float, contraction_ratio: float,
) -> float:  # fmt: skip
    """Injector-face pressure (bar) whose FAC infinite-area pressure equals pc_bar."""
    if contraction_ratio <= 1.0:
        raise ValueError(f"contraction ratio must be > 1, got {contraction_ratio}")
    args = (fuel, oxidizer, t_fuel_k, t_ox_k, of_ratio)

    def residual(p_inj: float) -> float:
        return _fac_inf_pressure(*args, p_inj, contraction_ratio) - pc_bar

    # The Rayleigh loss only lowers pressure, so the root lies above pc; brentq raises
    # loudly if 2x pc does not bracket it.
    return float(brentq(residual, pc_bar, 2.0 * pc_bar, xtol=1e-9 * pc_bar))


@model(
    source=Source.from_library(
        "cea",
        function="RocketSolver(iac=False, ac_at): finite-area combustor, injector-face pressure",
        citations=(
            RP_1311_P1.model_copy(update={"locator": "ch. 6, Fig. 6.1 and sec. 6.4 (FAC)"}),
            TP_2002_211556,
        ),
    ),
    fidelity=Fidelity.L1,
    inputs={**_COMMON_INPUTS, "contraction_ratio": "[]"},
    options=("fuel", "oxidizer"),
    output="[pressure]",
    assumptions=(
        "finite-area combustor (FAC): 1D, adiabatic, equilibrium; the Rayleigh (heat-addition) "
        "pressure loss between injector face and combustor end",
        "spec chamber pressure = the FAC infinite-area point (nozzle stagnation, used for c*); "
        "performance stays on the IAC model at that pressure",
    ),
)
def injector_end_pressure(
    fuel_temperature: Quantity,
    oxidizer_temperature: Quantity,
    mixture_ratio: Quantity,
    chamber_pressure: Quantity,
    contraction_ratio: Quantity,
    fuel: str,
    oxidizer: str,
) -> Quantity:
    """(p_c)_i of SP-125 eq. (4-44): pressure at the injector face for a finite chamber."""
    return Q_(
        _injector_end_pressure(
            fuel, oxidizer, _f(fuel_temperature, "K"), _f(oxidizer_temperature, "K"),
            _f(mixture_ratio, ""), _f(chamber_pressure, "bar"), _f(contraction_ratio, ""),
        ),
        "bar",
    )  # fmt: skip


INJECTOR_END_PRESSURE = injector_end_pressure
