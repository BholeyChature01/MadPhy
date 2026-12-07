"""Rocket engine spec, schema "1" (CLAUDE.md §7.1, first subset).

Covers what Phase 1 computes: propellants, mixture ratio, chamber pressure, thrust, nozzle
expansion and design ambient. Later phases add fields (burn time, material, process, margins)
with a schema bump.
"""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from madphy.core.spec import SpecBase
from madphy.core.units import Q_, Force, Pressure, Quantity, Temperature

__all__ = [
    "AreaRatio",
    "ExitPressure",
    "Expansion",
    "Propellant",
    "Propellants",
    "RocketEngineSpec",
]

_FROZEN = ConfigDict(frozen=True, extra="forbid")


def _positive(v: Quantity) -> Quantity:
    if v.magnitude <= 0:
        raise ValueError(f"must be > 0, got {v}")
    return v


class Propellant(BaseModel):
    model_config = _FROZEN

    name: str = Field(min_length=1, description="NASA CEA species name, e.g. 'RP-1', 'O2(L)'")
    temperature: Temperature = Field(description="Injection temperature")

    @field_validator("temperature")
    @classmethod
    def _temperature_positive(cls, v: Quantity) -> Quantity:
        return _positive(v)


class Propellants(BaseModel):
    model_config = _FROZEN

    fuel: Propellant
    oxidizer: Propellant


class ExitPressure(BaseModel):
    """Nozzle expanded to this exit pressure."""

    model_config = _FROZEN

    exit_pressure: Pressure

    @field_validator("exit_pressure")
    @classmethod
    def _pe_positive(cls, v: Quantity) -> Quantity:
        return _positive(v)


class AreaRatio(BaseModel):
    """Nozzle with this exit area ratio A_e/A_t."""

    model_config = _FROZEN

    area_ratio: float = Field(gt=1.0)


# Exactly one of the two: extra="forbid" lets only one shape match.
Expansion = ExitPressure | AreaRatio


class RocketEngineSpec(SpecBase):
    DOMAIN: ClassVar[str] = "rocket_engine"
    SCHEMA_VERSION: ClassVar[str] = "1"

    propellants: Propellants
    mixture_ratio: float = Field(gt=0.0, description="Oxidizer-to-fuel mass ratio O/F")
    chamber_pressure: Pressure
    thrust: Force = Field(description="Thrust at the design ambient pressure")
    expansion: Expansion
    ambient_pressure: Pressure = Field(Q_(1.0, "atm"), description="Design ambient pressure")
    chemistry: Literal["equilibrium", "frozen_chamber", "frozen_throat"] = "equilibrium"
    nozzle_type: Literal["bell"] = "bell"

    @field_validator("chamber_pressure", "thrust")
    @classmethod
    def _strictly_positive(cls, v: Quantity) -> Quantity:
        return _positive(v)

    @field_validator("ambient_pressure")
    @classmethod
    def _non_negative(cls, v: Quantity) -> Quantity:
        if v.magnitude < 0:
            raise ValueError(f"must be >= 0, got {v}")
        return v
