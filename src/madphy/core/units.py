"""Units: one shared pint registry plus pydantic v2 field types for physical quantities.

Rules enforced here (CLAUDE.md §5, "No bare floats across module boundaries"):

* There is exactly one :class:`pint.UnitRegistry` (``ureg``). It is also pint's application
  registry, so pickled quantities restore into it (pint docs, "Using Pint in your projects").
* Spec fields must carry units. ``"7 MPa"``, ``{"value": 7, "unit": "MPa"}`` and ``Quantity``
  objects are accepted. Bare numbers are rejected, including dimensionless ones (write
  ``"2.5 dimensionless"``).
* Magnitudes must be finite.

Unit definitions come from pint's bundled ``default_en.txt``. For example, 1 atm = 101325 Pa
exactly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Annotated, Any

import numpy as np
import pint
from pydantic import GetCoreSchemaHandler, GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import core_schema

from madphy.core.errors import UnitError

ureg: pint.UnitRegistry = pint.UnitRegistry()
pint.set_application_registry(ureg)  # type: ignore[no-untyped-call]

Quantity = pint.Quantity
"""Type used for annotations. Build instances with :data:`Q_`."""

Q_ = ureg.Quantity

__all__ = [
    "Q_",
    "Area",
    "Dimensionless",
    "Force",
    "Length",
    "Mass",
    "MassFlow",
    "Pressure",
    "Quantity",
    "QuantityAnnotation",
    "Temperature",
    "Time",
    "Velocity",
    "is_array",
    "is_quantity",
    "magnitude_in",
    "quantity_from_dict",
    "quantity_to_dict",
    "require_dimensionality",
    "ureg",
]


def is_quantity(obj: object) -> bool:
    """Return True if ``obj`` is a pint Quantity (from any registry)."""
    return isinstance(obj, pint.Quantity)


def _ensure_finite(q: Quantity) -> None:
    mag = q.magnitude
    if isinstance(mag, np.ndarray):
        finite = bool(np.all(np.isfinite(mag)))
    else:
        finite = math.isfinite(float(mag))
    if not finite:
        raise UnitError(f"magnitude must be finite, got {q!r}")


def require_dimensionality(q: object, dimensionality: str) -> Quantity:
    """Return ``q`` unchanged if it is a finite Quantity with the given dimensionality.

    ``dimensionality`` uses pint syntax, for example ``"[pressure]"``, ``"[length]**2"``
    or ``"[]"`` for dimensionless.

    Raises:
        UnitError: ``q`` is not a Quantity, has another dimensionality, or is not finite.
    """
    if not is_quantity(q):
        raise UnitError(
            f"expected a Quantity with dimensionality {dimensionality}, "
            f"got {type(q).__name__} {q!r}"
        )
    assert isinstance(q, pint.Quantity)
    if not q.check(dimensionality):
        raise UnitError(f"expected dimensionality {dimensionality}, got {q.dimensionality} ({q!r})")
    _ensure_finite(q)
    return q


def magnitude_in(q: Quantity, unit: str) -> float:
    """Return the scalar magnitude of ``q`` expressed in ``unit``.

    Use this at the edge of numerical kernels that work on plain floats.
    """
    return float(q.to(unit).magnitude)


def _as_float(q: Quantity) -> Quantity:
    """Normalize integer magnitudes to float, so ``7 MPa`` and ``7.0 MPa`` serialize alike."""
    mag = q.magnitude
    if isinstance(mag, int) and not isinstance(mag, bool):
        return Q_(float(mag), q.units)
    if isinstance(mag, np.ndarray) and mag.dtype != np.float64:
        return Q_(mag.astype(np.float64), q.units)
    return q


def is_array(q: Quantity) -> bool:
    """True if ``q`` holds a list of values (a contour or curve) instead of one number."""
    return isinstance(q.magnitude, np.ndarray)


def quantity_to_dict(q: Quantity) -> dict[str, Any]:
    """Serialize as ``{"value": float | list[float], "unit": str}`` (long unit names).

    1-D arrays (list-valued results) become JSON lists; anything with more dimensions is refused.
    """
    if is_array(q):
        mag = np.asarray(q.magnitude, dtype=np.float64)
        if mag.ndim != 1:
            raise UnitError(f"only 1-D list-valued quantities are supported, got shape {mag.shape}")
        return {"value": [float(x) for x in mag], "unit": str(q.units)}
    return {"value": float(q.magnitude), "unit": str(q.units)}


def _parse_unit_string(raw: str) -> Quantity:
    try:
        q = Q_(raw)
    except (pint.errors.UndefinedUnitError, pint.errors.DefinitionSyntaxError) as exc:
        raise UnitError(f"cannot parse unit in {raw!r}: {exc}") from exc
    except Exception as exc:  # tokenizer errors from malformed strings
        raise UnitError(f"cannot parse quantity {raw!r} (expected e.g. '7 MPa'): {exc}") from exc
    if not is_quantity(q) or (q.unitless and "dimensionless" not in raw):
        raise UnitError(
            f"{raw!r} has no unit; write the unit explicitly (e.g. '7 MPa' or '2.5 dimensionless')"
        )
    return q


def quantity_from_dict(data: dict[str, Any]) -> Quantity:
    """Inverse of :func:`quantity_to_dict`. Requires exactly the keys ``value`` and ``unit``."""
    if set(data) != {"value", "unit"}:
        raise UnitError(
            f"quantity dict must have exactly keys 'value' and 'unit', got {sorted(data)}"
        )
    value, unit = data["value"], data["unit"]
    if isinstance(value, list):
        if not value or any(isinstance(v, bool) or not isinstance(v, int | float) for v in value):
            raise UnitError(f"quantity 'value' list must be non-empty numbers, got {value!r}")
        value = np.asarray(value, dtype=np.float64)
    elif isinstance(value, bool) or not isinstance(value, int | float):
        raise UnitError(f"quantity 'value' must be a number, got {value!r}")
    if not isinstance(unit, str) or not unit.strip():
        raise UnitError(f"quantity 'unit' must be a non-empty string, got {unit!r}")
    try:
        units = ureg.Unit(unit)
    except (pint.errors.UndefinedUnitError, pint.errors.DefinitionSyntaxError) as exc:
        raise UnitError(f"unknown unit {unit!r}: {exc}") from exc
    return Q_(value, units)


@dataclass(frozen=True, slots=True)
class QuantityAnnotation:
    """Pydantic metadata that validates a field as a finite :class:`Quantity`.

    Usage: ``Annotated[Quantity, QuantityAnnotation("[pressure]")]``. Leave
    ``dimensionality`` as ``None`` to accept any dimension (units still required).
    """

    dimensionality: str | None = None
    allow_array: bool = False  # spec fields stay scalar; provenance Values may be lists

    def validate(self, raw: object) -> Quantity:
        if is_quantity(raw):
            assert isinstance(raw, pint.Quantity)
            q = raw if raw._REGISTRY is ureg else Q_(raw.magnitude, str(raw.units))
        elif isinstance(raw, str):
            q = _parse_unit_string(raw)
        elif isinstance(raw, dict):
            q = quantity_from_dict(raw)
        else:
            raise UnitError(
                f"expected a quantity with a unit, e.g. '7 MPa' or "
                f"{{'value': 7, 'unit': 'MPa'}}; got bare {type(raw).__name__} {raw!r}"
            )
        q = _as_float(q)
        if is_array(q) and not self.allow_array:
            raise UnitError(f"expected a single value, got a list: {q!r}")
        if self.dimensionality is not None:
            return require_dimensionality(q, self.dimensionality)
        _ensure_finite(q)
        return q

    def __get_pydantic_core_schema__(
        self, source_type: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_plain_validator_function(
            self.validate,
            serialization=core_schema.plain_serializer_function_ser_schema(
                quantity_to_dict, when_used="always"
            ),
        )

    def __get_pydantic_json_schema__(
        self, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        desc = "Physical quantity with unit"
        if self.dimensionality is not None:
            desc += f" (dimensionality {self.dimensionality})"
        return {
            "description": desc,
            "anyOf": [
                {"type": "string", "examples": ["7 MPa"]},
                {
                    "type": "object",
                    "properties": {"value": {"type": "number"}, "unit": {"type": "string"}},
                    "required": ["value", "unit"],
                    "additionalProperties": False,
                },
            ],
        }


Pressure = Annotated[Quantity, QuantityAnnotation("[pressure]")]
Temperature = Annotated[Quantity, QuantityAnnotation("[temperature]")]
Length = Annotated[Quantity, QuantityAnnotation("[length]")]
Area = Annotated[Quantity, QuantityAnnotation("[area]")]
Mass = Annotated[Quantity, QuantityAnnotation("[mass]")]
MassFlow = Annotated[Quantity, QuantityAnnotation("[mass] / [time]")]
Force = Annotated[Quantity, QuantityAnnotation("[force]")]
Velocity = Annotated[Quantity, QuantityAnnotation("[velocity]")]
Time = Annotated[Quantity, QuantityAnnotation("[time]")]
Dimensionless = Annotated[Quantity, QuantityAnnotation("[]")]
