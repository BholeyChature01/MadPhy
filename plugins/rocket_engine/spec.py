"""Rocket engine spec, schema "3" (CLAUDE.md §7.1, subset).

Propellants, mixture ratio, chamber pressure, thrust, nozzle expansion, design ambient and the
nozzle section, whose ``type`` picks the nozzle designer (``rocket_engine.nozzle.DESIGNERS``).
Schema "1" had ``nozzle_type`` instead of ``nozzle``; schema "2" had no chamber, wall or cowl
inputs (added for Phase 3 geometry). The optional bell ``cooling`` section (Phase 4) keeps
schema "3": specs without it are unchanged and report cooling as not computed.
"""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from madphy.core.spec import SpecBase
from madphy.core.units import Q_, Dimensionless, Force, Length, Pressure, Quantity, Temperature

__all__ = [
    "AnnularAerospikeNozzle",
    "AreaRatio",
    "BellNozzle",
    "Chamber",
    "Cooling",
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


class Chamber(BaseModel):
    """Combustion chamber shape inputs. User-supplied design choices: no defaults (CLAUDE.md §4)."""

    model_config = _FROZEN

    characteristic_length: Length = Field(description="L* = V_c / A_t (chamber incl. convergent)")
    contraction_ratio: float = Field(gt=1.0, description="Chamber area / throat area")
    convergent_half_angle: Dimensionless = Field(description="Converging cone half-angle")

    @field_validator("characteristic_length")
    @classmethod
    def _l_star_positive(cls, v: Quantity) -> Quantity:
        return _positive(v)

    @field_validator("convergent_half_angle")
    @classmethod
    def _angle_range(cls, v: Quantity) -> Quantity:
        if not 0.0 < v.m_as("degree") < 90.0:
            raise ValueError(f"must be between 0 and 90 deg, got {v}")
        return v


class Cooling(BaseModel):
    """Regenerative cooling inputs (Phase 4). All user-supplied, no defaults (CLAUDE.md §4).

    The fuel is the coolant. Channels are straight, axial and of constant height, rib width and
    liner thickness along the engine. The two temperature limits are the user's allowables:
    MadPhy has no cited allowable for them yet.
    """

    model_config = _FROZEN

    material: str = Field(
        min_length=1, description="Wall material table in madphy.materials, e.g. cucrzr_lpbf_aged"
    )
    channel_count: int = Field(ge=1, description="Number of cooling channels around the engine")
    channel_height: Length = Field(description="Radial channel height")
    rib_width: Length = Field(description="Land (rib) width between channels")
    liner_thickness: Length = Field(description="Hot-wall thickness between gas and channel")
    channel_roughness: Length = Field(description="Absolute channel wall roughness (Colebrook)")
    throat_curvature_ratio: float = Field(
        gt=0.0, description="Throat radius of curvature / throat radius (Bartz)"
    )
    coolant_inlet_pressure: Pressure = Field(description="Coolant pressure at the nozzle exit")
    hot_wall_temperature_limit: Temperature = Field(description="Allowable gas-side wall T")
    coolant_wall_temperature_limit: Temperature = Field(
        description="Allowable coolant-side wall T (decomposition / coking)"
    )

    @field_validator(
        "channel_height", "rib_width", "liner_thickness", "coolant_inlet_pressure",
        "hot_wall_temperature_limit", "coolant_wall_temperature_limit",
    )  # fmt: skip
    @classmethod
    def _positive(cls, v: Quantity) -> Quantity:
        return _positive(v)

    @field_validator("channel_roughness")
    @classmethod
    def _non_negative(cls, v: Quantity) -> Quantity:
        if v.magnitude < 0:
            raise ValueError(f"must be >= 0, got {v}")
        return v


class BellNozzle(BaseModel):
    """Bell nozzle. v1 contour: ideal minimum-length (method of characteristics)."""

    model_config = _FROZEN

    type: Literal["bell"]
    contour: Literal["ideal_minimum_length"] = "ideal_minimum_length"
    chamber: Chamber
    wall_thickness: Length = Field(description="Wall thickness; not structurally checked yet")
    cooling: Cooling | None = Field(default=None, description="Regenerative cooling (Phase 4)")

    @field_validator("wall_thickness")
    @classmethod
    def _t_positive(cls, v: Quantity) -> Quantity:
        return _positive(v)


class AnnularAerospikeNozzle(BaseModel):
    """Annular aerospike (plug). v1 contour: ideal full-length plug (method of characteristics)."""

    model_config = _FROZEN

    type: Literal["annular_aerospike"]
    contour: Literal["ideal_full_length"] = "ideal_full_length"
    cowl_length: Length = Field(description="Axial length of the cowl ring, ending at the lip")
    wall_thickness: Length = Field(description="Cowl wall thickness; not structurally checked")

    @field_validator("cowl_length", "wall_thickness")
    @classmethod
    def _positive_length(cls, v: Quantity) -> Quantity:
        return _positive(v)


# One model per nozzle type, discriminated on "type".
Nozzle = Annotated[BellNozzle | AnnularAerospikeNozzle, Field(discriminator="type")]

_V1_HINT = (
    'schema "1" is no longer supported: set "schema_version": "3" and replace '
    '"nozzle_type": "bell" with a "nozzle" section (see examples/kerolox_5kN_bell/spec.json)'
)
_V2_HINT = (
    'schema "2" is no longer supported: set "schema_version": "3" and add to "nozzle": for a '
    'bell, "chamber" {characteristic_length, contraction_ratio, convergent_half_angle} and '
    '"wall_thickness"; for an annular aerospike, "cowl_length" and "wall_thickness"'
)


class RocketEngineSpec(SpecBase):
    DOMAIN: ClassVar[str] = "rocket_engine"
    SCHEMA_VERSION: ClassVar[str] = "3"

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
    def _explain_old_schema(cls, data: Any) -> Any:
        hint = {"1": _V1_HINT, "2": _V2_HINT}
        if isinstance(data, dict) and data.get("schema_version") in hint:
            raise ValueError(hint[data["schema_version"]])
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
