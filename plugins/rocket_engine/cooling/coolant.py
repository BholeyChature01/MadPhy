"""Coolant properties from CoolProp (Bell et al. 2014), keyed by the CEA propellant name.

Methane is CoolProp's reference fluid (Setzmann & Wagner EOS). CoolProp has no RP-1 model, so
RP-1 uses pure n-dodecane as a stand-in. Its error is computed here against the RP-1 surrogate
of Huber, Lemmon, Ott & Bruno, Energy & Fuels 23 (2009) 3083, Table 3 (288.7 K, 101.325 kPa);
that surrogate itself matches measured RP-1 within 0.4 % density, 2 % viscosity and 4 % thermal
conductivity (same paper, Conclusions). The error is only known at that one state.

Liquid hydrogen ("H2(L)") is CoolProp's para-hydrogen (Leachman et al., J. Phys. Chem. Ref. Data
38 (2009) 721). LH2 stored for some time is near-equilibrium para at about 20 K; the sources
used here (NASA TN D-7207) do not state the ortho/para form, so it is labelled an assumption.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from functools import cache
from typing import Any

from madphy.core.errors import MadPhyError

__all__ = ["CP", "Coolant", "CoolantError", "CoolantState", "coolant_for"]

CP: Any = importlib.import_module("CoolProp.CoolProp")

# Huber et al. (2009) Table 3, RP-1 surrogate at 288.7 K and 101.325 kPa; critical point.
_RP1_REF = {"T": 288.7, "p": 101325.0, "rho": 808.1, "mu": 1.90e-3, "k": 112.76e-3}
_RP1_CRIT = {"T": 677.0, "p": 2210e3}


class CoolantError(MadPhyError, ValueError):
    """No coolant model for a propellant, or CoolProp could not evaluate a state."""


@dataclass(frozen=True)
class CoolantState:
    temperature: float
    density: float
    viscosity: float
    conductivity: float
    cp: float

    @property
    def prandtl(self) -> float:
        return self.viscosity * self.cp / self.conductivity


@dataclass(frozen=True)
class Coolant:
    propellant: str
    fluid: str
    stand_in: str | None
    critical_pressure: float

    def enthalpy(self, temperature: float, pressure: float) -> float:
        return float(self._call("H", "T", temperature, "P", pressure))

    def state(self, pressure: float, enthalpy: float) -> CoolantState:
        props = [self._call(k, "P", pressure, "H", enthalpy) for k in ("T", "D", "V", "L", "C")]
        return CoolantState(*(float(v) for v in props))

    def saturation_temperature(self, pressure: float) -> float | None:
        """Boiling temperature at ``pressure``; None at or above the critical pressure."""
        if pressure >= self.critical_pressure:
            return None
        return float(self._call("T", "P", pressure, "Q", 0.0))

    def _call(self, out: str, k1: str, v1: float, k2: str, v2: float) -> float:
        try:
            return float(CP.PropsSI(out, k1, v1, k2, v2, self.fluid))
        except ValueError as exc:
            raise CoolantError(
                f"CoolProp {self.fluid}: {out} at {k1}={v1:g}, {k2}={v2:g} failed: {exc}"
            ) from exc


def _pct(model: float, ref: float) -> str:
    return f"{(model / ref - 1) * 100:+.1f} %"


@cache
def _rp1_stand_in_note() -> str:
    t, p, f = _RP1_REF["T"], _RP1_REF["p"], "n-Dodecane"
    rho, mu, k = (float(CP.PropsSI(q, "T", t, "P", p, f)) for q in ("D", "V", "L"))
    tc, pc = float(CP.PropsSI("Tcrit", f)), float(CP.PropsSI("Pcrit", f))
    return (
        "RP-1 coolant modelled as pure n-dodecane (CoolProp has no RP-1). Versus the RP-1 "
        "surrogate of Huber et al. 2009 (Table 3, 288.7 K, 1 atm): density "
        f"{_pct(rho, _RP1_REF['rho'])}, viscosity {_pct(mu, _RP1_REF['mu'])}, thermal "
        f"conductivity {_pct(k, _RP1_REF['k'])}; critical point {tc:.0f} K / {pc / 1e6:.2f} MPa "
        f"vs {_RP1_CRIT['T']:.0f} K / {_RP1_CRIT['p'] / 1e6:.2f} MPa. Error known at that one "
        "state only; higher conductivity and lower viscosity make the coolant-side heat "
        "transfer optimistic (wall temperatures low)"
    )


@cache
def coolant_for(propellant: str) -> Coolant:
    if propellant == "CH4(L)":
        fluid, note = "Methane", None
    elif propellant == "O2(L)":  # injector oxidizer (Phase 5), never a coolant here
        fluid, note = "Oxygen", None
    elif propellant == "H2(L)":
        fluid = "ParaHydrogen"
        note = (
            "para-hydrogen assumed for liquid hydrogen (ortho/para form not stated; CoolProp "
            "Leachman et al. 2009 EOS)"
        )
    elif propellant == "RP-1":
        fluid, note = "n-Dodecane", _rp1_stand_in_note()
    else:
        raise CoolantError(
            f"no coolant model for propellant {propellant!r}; supported: CH4(L), RP-1, H2(L), O2(L)"
        )
    return Coolant(propellant, fluid, note, float(CP.PropsSI("Pcrit", fluid)))
