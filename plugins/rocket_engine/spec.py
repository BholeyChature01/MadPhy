"""Rocket engine spec, schema "3" (CLAUDE.md §7.1, subset).

Propellants, mixture ratio, chamber pressure, thrust, nozzle expansion, design ambient and the
nozzle section, whose ``type`` picks the nozzle designer (``rocket_engine.nozzle.DESIGNERS``).
Schema "1" had ``nozzle_type`` instead of ``nozzle``; schema "2" had no chamber, wall or cowl
inputs (added for Phase 3 geometry). The optional bell ``cooling`` section (Phase 4), its
``structure`` subsection, the ``injector`` and ``feed`` sections (Phase 5) and the ``assembly``
section (Phase 6) keep schema "3": specs without them are unchanged and report those results as
not computed.
"""

from __future__ import annotations

from itertools import pairwise
from typing import Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from madphy.core.spec import SpecBase
from madphy.core.units import (
    Q_,
    Dimensionless,
    Force,
    Length,
    Pressure,
    Quantity,
    QuantityAnnotation,
    Temperature,
)
from madphy.manufacturing import load_rules

__all__ = [
    "AnnularAerospikeNozzle",
    "AreaRatio",
    "Assembly",
    "BellNozzle",
    "Chamber",
    "Cooling",
    "ExitPressure",
    "Expansion",
    "Feed",
    "Injector",
    "Nozzle",
    "Propellant",
    "Propellants",
    "RocketEngineSpec",
    "Structure",
]

_FROZEN = ConfigDict(frozen=True, extra="forbid")
ThermalExpansion = Annotated[Quantity, QuantityAnnotation("1 / [temperature]")]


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


class Structure(BaseModel):
    """Liner and jacket stress inputs (Phase 5).

    Yield strength and thermal expansion come from the cooling material's sourced table
    (``madphy.materials``) at each segment's temperature, unless given here as overrides. The
    modulus, Poisson's ratio and safety factor are user-supplied: no cited source for them yet.
    """

    model_config = _FROZEN

    elastic_modulus: Pressure = Field(description="Young's modulus at the wall temperature")
    poisson_ratio: float = Field(gt=0.0, lt=0.5, description="Poisson's ratio")
    safety_factor: float = Field(ge=1.0, description="Applied stress multiplier, >= 1")
    thermal_expansion: ThermalExpansion | None = Field(
        default=None,
        description="Override: one linear expansion coefficient (default: material table)",
    )
    yield_strength: Pressure | None = Field(
        default=None, description="Override: one yield stress (default: material table at T)"
    )
    yield_strength_temperature: Temperature | None = Field(
        default=None, description="Highest wall temperature the override yield applies to"
    )

    @field_validator(
        "elastic_modulus", "thermal_expansion", "yield_strength", "yield_strength_temperature"
    )
    @classmethod
    def _positive(cls, v: Quantity | None) -> Quantity | None:
        return None if v is None else _positive(v)

    @model_validator(mode="after")
    def _yield_pair(self) -> Structure:
        if (self.yield_strength is None) != (self.yield_strength_temperature is None):
            raise ValueError("give yield_strength and yield_strength_temperature together")
        return self


_CHANNEL_CONSTANTS = ("channel_count", "channel_height", "rib_width", "liner_thickness")


class CoolingStation(BaseModel):
    """Channel geometry at one axial station (``Cooling.stations``)."""

    model_config = _FROZEN

    x: Length = Field(description="Axial position, 0 at the throat, positive downstream")
    channel_count: int = Field(ge=1, description="Number of channels from this station on")
    channel_height: Length = Field(description="Radial channel height")
    rib_width: Length = Field(description="Land (rib) width between channels")
    liner_thickness: Length = Field(description="Hot-wall thickness between gas and channel")

    @field_validator("channel_height", "rib_width", "liner_thickness")
    @classmethod
    def _positive(cls, v: Quantity) -> Quantity:
        return _positive(v)


class Cooling(BaseModel):
    """Regenerative cooling inputs (Phase 4). All user-supplied, no defaults (CLAUDE.md §4).

    The fuel is the coolant. Channels are straight and axial. Give either the four constant
    channel fields (``channel_count``, ``channel_height``, ``rib_width``, ``liner_thickness``)
    or ``stations``: height, rib width and liner thickness then interpolate linearly in x
    between stations, the count steps at each station's x (a bifurcation), and the wall outside
    the table holds the end station's values. The two temperature limits are the user's
    allowables: MadPhy has no cited allowable for them yet.
    """

    model_config = _FROZEN

    material: str = Field(
        min_length=1, description="Wall material table in madphy.materials, e.g. cucrzr_lpbf_aged"
    )
    channel_count: int | None = Field(
        default=None, ge=1, description="Number of cooling channels around the engine"
    )
    channel_height: Length | None = Field(default=None, description="Radial channel height")
    rib_width: Length | None = Field(default=None, description="Land (rib) width between channels")
    liner_thickness: Length | None = Field(
        default=None, description="Hot-wall thickness between gas and channel"
    )
    stations: list[CoolingStation] | None = Field(
        default=None, description="Channel geometry by axial station (instead of the constants)"
    )
    channel_roughness: Length = Field(description="Absolute channel wall roughness (Colebrook)")
    throat_curvature_ratio: float | None = Field(
        default=None,
        gt=0.0,
        description=(
            "Throat radius of curvature / throat radius for Bartz; give it in the nozzle "
            "section instead to round the contour's throat too"
        ),
    )
    coolant_inlet_pressure: Pressure = Field(description="Coolant pressure at the nozzle exit")
    hot_wall_temperature_limit: Temperature = Field(description="Allowable gas-side wall T")
    coolant_wall_temperature_limit: Temperature = Field(
        description="Allowable coolant-side wall T (decomposition / coking)"
    )
    structure: Structure | None = Field(default=None, description="Stress inputs (Phase 5)")

    @field_validator(
        "channel_height", "rib_width", "liner_thickness", "coolant_inlet_pressure",
        "hot_wall_temperature_limit", "coolant_wall_temperature_limit",
    )  # fmt: skip
    @classmethod
    def _positive(cls, v: Quantity | None) -> Quantity | None:
        return None if v is None else _positive(v)

    @model_validator(mode="after")
    def _geometry_source(self) -> Cooling:
        given = [getattr(self, k) is not None for k in _CHANNEL_CONSTANTS]
        if self.stations is None:
            if not all(given):
                raise ValueError(
                    "give either all of channel_count, channel_height, rib_width, "
                    "liner_thickness or stations"
                )
            return self
        if any(given):
            found = ", ".join(k for k, g in zip(_CHANNEL_CONSTANTS, given, strict=True) if g)
            raise ValueError(
                f"give either the constant channel fields or stations, not both (found {found})"
            )
        if len(self.stations) < 2:
            raise ValueError("stations needs >= 2 stations (use the constant fields for one)")
        xs = [st.x.m_as("m") for st in self.stations]
        if any(b <= a for a, b in pairwise(xs)):
            raise ValueError("stations must have strictly increasing x")
        return self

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
    throat_curvature_ratio: float | None = Field(
        default=None,
        gt=0.0,
        description=(
            "Downstream throat wall radius of curvature / throat radius: rounded throat with "
            "Sauer's start line (NACA TM 1147); absent = sharp corner. Also used by Bartz."
        ),
    )
    chamber: Chamber
    wall_thickness: Length = Field(
        description="Wall thickness; stress-checked only via cooling.structure (Phase 5)"
    )
    cooling: Cooling | None = Field(default=None, description="Regenerative cooling (Phase 4)")

    @field_validator("wall_thickness")
    @classmethod
    def _t_positive(cls, v: Quantity) -> Quantity:
        return _positive(v)

    @model_validator(mode="after")
    def _one_curvature_ratio(self) -> BellNozzle:
        if self.cooling is None:
            return self
        mine, theirs = self.throat_curvature_ratio, self.cooling.throat_curvature_ratio
        if mine is None and theirs is None:
            raise ValueError("a cooled bell needs nozzle.throat_curvature_ratio (Bartz uses it)")
        if mine is not None and theirs is not None and mine != theirs:
            raise ValueError(
                f"nozzle.throat_curvature_ratio ({mine}) and "
                f"nozzle.cooling.throat_curvature_ratio ({theirs}) must be equal"
            )
        return self


class AnnularAerospikeNozzle(BaseModel):
    """Annular aerospike (plug). v1 contour: ideal full-length plug (method of characteristics)."""

    model_config = _FROZEN

    type: Literal["annular_aerospike"]
    contour: Literal["ideal_full_length"] = "ideal_full_length"
    cowl_length: Length = Field(description="Axial length of the cowl ring, ending at the lip")
    wall_thickness: Length = Field(description="Cowl wall thickness; not structurally checked")
    truncation_fraction: float = Field(
        default=0.0,
        ge=0.0,
        lt=1.0,
        description=(
            "Fraction of the full plug length removed from the tip, leaving a flat base "
            "(0 = full length). Base pressure is not estimated."
        ),
    )

    @field_validator("cowl_length", "wall_thickness")
    @classmethod
    def _positive_length(cls, v: Quantity) -> Quantity:
        return _positive(v)


class Injector(BaseModel):
    """Injector sizing inputs (Phase 5). O-F-O triplet: per element two oxidizer jets impinge
    on one fuel jet (NASA TP-2862 Fig. 4), so N elements have N fuel and 2N oxidizer holes. The
    pressure drops are sizing targets; the discharge coefficients are user-supplied (SP-125:
    "determined accurately by experiment (water flow tests)").
    """

    model_config = _FROZEN

    type: Literal["triplet_ofo"]
    element_count: int = Field(ge=1, description="Number of O-F-O triplet elements")
    fuel_pressure_drop: Pressure = Field(description="Fuel injector pressure drop (target)")
    oxidizer_pressure_drop: Pressure = Field(description="Oxidizer injector pressure drop")
    fuel_discharge_coefficient: float = Field(gt=0.0, le=1.0)
    oxidizer_discharge_coefficient: float = Field(gt=0.0, le=1.0)

    @field_validator("fuel_pressure_drop", "oxidizer_pressure_drop")
    @classmethod
    def _positive(cls, v: Quantity) -> Quantity:
        return _positive(v)


class Feed(BaseModel):
    """Pressure-fed budget inputs (Phase 5): lumped line + valve losses per side and the
    highest tank pressure available. All user-supplied.
    """

    model_config = _FROZEN

    fuel_line_pressure_drop: Pressure = Field(description="Tank to injector (or jacket inlet)")
    oxidizer_line_pressure_drop: Pressure = Field(description="Tank to injector manifold")
    fuel_tank_pressure_limit: Pressure
    oxidizer_tank_pressure_limit: Pressure

    @field_validator("fuel_tank_pressure_limit", "oxidizer_tank_pressure_limit")
    @classmethod
    def _positive(cls, v: Quantity) -> Quantity:
        return _positive(v)

    @field_validator("fuel_line_pressure_drop", "oxidizer_line_pressure_drop")
    @classmethod
    def _non_negative(cls, v: Quantity) -> Quantity:
        if v.magnitude < 0:
            raise ValueError(f"must be >= 0, got {v}")
        return v


class _PositiveLengths(BaseModel):
    """Every quantity field must be > 0 (lengths here; the angle is checked separately)."""

    model_config = _FROZEN

    @model_validator(mode="after")
    def _all_positive(self) -> Any:
        for name in type(self).model_fields:
            v = getattr(self, name)
            if hasattr(v, "magnitude") and v.magnitude <= 0:
                raise ValueError(f"{name} must be > 0, got {v}")
        return self


class CoolantManifold(_PositiveLengths):
    """Inlet (nozzle exit end) and outlet (injector end) coolant rings, each in a raised boss
    with one radial port. The ring spans the channel floor to ``height`` above the channels."""

    height: Length = Field(description="Ring height above the channel tops (radial)")
    length: Length = Field(description="Axial length of each ring")
    port_diameter: Length = Field(description="Radial port into each ring")


class InjectorBody(_PositiveLengths):
    """Injector body closing the chamber (one print with it). From the chamber side: face plate,
    fuel manifold groove, separating wall, oxidizer dome, back wall. O-F-O triplets on one ring:
    fuel holes axial, oxidizer holes in the element's meridional plane aimed at the fuel jet
    ``impingement_distance`` downstream of the face."""

    face_thickness: Length
    element_ring_radius: Length = Field(description="Radius of the fuel holes' circle")
    impingement_half_angle: Dimensionless = Field(description="Oxidizer jet angle to the axis")
    impingement_distance: Length = Field(description="Face to the impingement point")
    fuel_manifold_width: Length = Field(description="Radial width of the fuel groove")
    fuel_manifold_height: Length = Field(description="Axial height of the fuel groove")
    manifold_separation: Length = Field(description="Wall between fuel groove and oxidizer dome")
    oxidizer_dome_height: Length
    oxidizer_dome_radius: Length
    back_wall_thickness: Length
    fuel_port_diameter: Length = Field(description="Radial fuel inlet into the groove")
    oxidizer_port_diameter: Length = Field(description="Axial oxidizer inlet into the dome")

    @field_validator("impingement_half_angle")
    @classmethod
    def _angle_range(cls, v: Quantity) -> Quantity:
        if not 0.0 < v.m_as("degree") < 90.0:
            raise ValueError(f"must be between 0 and 90 deg, got {v}")
        return v


class PressurePort(_PositiveLengths):
    """Chamber-pressure tap: axial from the face at ``radius``, then radially out."""

    diameter: Length
    radius: Length


class Flange(_PositiveLengths):
    """Mounting flange at the back of the injector body, 45-degree chamfer into the body."""

    outer_radius: Length
    thickness: Length
    bolt_count: int = Field(ge=1)
    bolt_circle_radius: Length
    bolt_hole_diameter: Length


class Assembly(BaseModel):
    """Phase 6 engine features (bell with ``cooling`` and ``injector``). All user-supplied
    design choices, no defaults (CLAUDE.md §4); the fit check verifies they fit together."""

    model_config = _FROZEN

    manufacturing_rules: str = Field(
        description="Rules file in madphy.manufacturing the AM checks apply, e.g. lpbf_gradl2022"
    )
    coolant_manifold: CoolantManifold
    injector: InjectorBody
    chamber_pressure_port: PressurePort
    flange: Flange | None = None

    @field_validator("manufacturing_rules")
    @classmethod
    def _known_rules(cls, v: str) -> str:
        load_rules(v)  # ManufacturingError (a ValueError) lists the known names
        return v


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
    injector: Injector | None = Field(default=None, description="Injector sizing (Phase 5)")
    feed: Feed | None = Field(default=None, description="Pressure-fed budget (Phase 5)")
    assembly: Assembly | None = Field(default=None, description="Engine features (Phase 6)")

    @model_validator(mode="after")
    def _assembly_needs(self) -> Any:
        nz = self.nozzle
        if self.assembly and not (
            isinstance(nz, BellNozzle) and nz.cooling is not None and self.injector is not None
        ):
            raise ValueError(
                "assembly needs a bell nozzle with a cooling section and an injector section"
            )
        return self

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
