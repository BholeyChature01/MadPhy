"""Rocket engine spec, schema "2" (CLAUDE.md §7.1, subset).

Propellants, mixture ratio, chamber pressure, thrust, nozzle expansion, design ambient and the
nozzle section, whose ``type`` picks the nozzle designer (``rocket_engine.nozzle.DESIGNERS``).
Schema "1" had ``nozzle_type`` instead of ``nozzle``. Later phases add fields (burn time,
material, process, margins) with a schema bump.
"""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from madphy.core.spec import SpecBase
from madphy.core.units import Q_, Force, Pressure, Quantity, Temperature

__all__ = [
    "AnnularAerospikeNozzle",
    "AreaRatio",
    "BellNozzle",
    "ExitPressure",
    "Expansion",
    "Nozzle",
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


class BellNozzle(BaseModel):
    """Bell nozzle. v1 contour: ideal minimum-length (method of characteristics)."""

    model_config = _FROZEN

    type: Literal["bell"]
    contour: Literal["ideal_minimum_length"] = "ideal_minimum_length"


class AnnularAerospikeNozzle(BaseModel):
    """Annular aerospike (plug). v1 contour: ideal full-length plug (method of characteristics)."""

    model_config = _FROZEN

    type: Literal["annular_aerospike"]
    contour: Literal["ideal_full_length"] = "ideal_full_length"


# One model per nozzle type, discriminated on "type".
Nozzle = Annotated[BellNozzle | AnnularAerospikeNozzle, Field(discriminator="type")]

_V1_HINT = (
    'schema "1" is no longer supported: set "schema_version": "2" and replace '
    '"nozzle_type": "bell" with "nozzle": {"type": "bell", "contour": "ideal_minimum_length"}'
)


class RocketEngineSpec(SpecBase):
    DOMAIN: ClassVar[str] = "rocket_engine"
    SCHEMA_VERSION: ClassVar[str] = "2"

    propellants: Propellants
    mixture_ratio: float = Field(gt=0.0, description="Oxidizer-to-fuel mass ratio O/F")
    chamber_pressure: Pressure
    thrust: Force = Field(description="Thrust at the design ambient pressure")
    expansion: Expansion
    ambient_pressure: Pressure = Field(Q_(1.0, "atm"), description="Design ambient pressure")
    chemistry: Literal["equilibrium", "frozen_chamber", "frozen_throat"] = "equilibrium"
    nozzle: Nozzle

    @model_validator(mode="before")
    @classmethod
    def _explain_v1(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("schema_version") == "1":
            raise ValueError(_V1_HINT)
        return data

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
