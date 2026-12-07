"""Code-verification tests for madphy.core.units.

Known answers come from exact SI definitions:
- 1 atm = 101325 Pa exactly (BIPM SI Brochure, 9th ed., 2019, Table 8).
- 1 MPa = 1e6 Pa (SI prefix definition).
"""

from __future__ import annotations

import math
import pickle
from typing import Annotated

import pint
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import BaseModel, ValidationError

from madphy.core.errors import MadPhyError, UnitError
from madphy.core.units import (
    Q_,
    Length,
    Pressure,
    Quantity,
    QuantityAnnotation,
    magnitude_in,
    quantity_from_dict,
    quantity_to_dict,
    require_dimensionality,
    ureg,
)


class _PressureModel(BaseModel):
    p: Pressure


class _AnyQuantityModel(BaseModel):
    q: Annotated[Quantity, QuantityAnnotation()]


# --- registry -------------------------------------------------------------------------------


def test_single_shared_registry_is_application_registry() -> None:
    assert pint.get_application_registry().get() is ureg


def test_q_builds_quantities_in_shared_registry() -> None:
    assert Q_(1.0, "m")._REGISTRY is ureg


# --- known answers --------------------------------------------------------------------------


def test_one_atmosphere_is_exactly_101325_pa() -> None:
    assert Q_(1, "atm").to("Pa").magnitude == pytest.approx(101325.0, rel=0, abs=1e-9)


def test_one_megapascal_is_1e6_pa() -> None:
    assert Q_(1, "MPa").to("Pa").magnitude == pytest.approx(1.0e6, rel=1e-15)


def test_magnitude_in_converts_to_requested_unit() -> None:
    assert magnitude_in(Q_(2.5, "MPa"), "Pa") == pytest.approx(2.5e6)


# --- dimensionality guard -------------------------------------------------------------------


def test_require_dimensionality_accepts_matching_quantity() -> None:
    q = Q_(3.0, "bar")
    assert require_dimensionality(q, "[pressure]") is q


def test_require_dimensionality_rejects_wrong_dimension() -> None:
    with pytest.raises(UnitError, match=r"\[pressure\]"):
        require_dimensionality(Q_(300.0, "K"), "[pressure]")


@pytest.mark.parametrize("bare", [1.0, 3, "7 MPa", None])
def test_require_dimensionality_rejects_non_quantities(bare: object) -> None:
    with pytest.raises(UnitError, match="Quantity"):
        require_dimensionality(bare, "[pressure]")


def test_unit_error_is_a_madphy_error() -> None:
    assert issubclass(UnitError, MadPhyError)


def test_require_dimensionality_rejects_non_finite() -> None:
    with pytest.raises(UnitError, match="finite"):
        require_dimensionality(Q_(math.nan, "Pa"), "[pressure]")


# --- pydantic field -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    ["7 MPa", {"value": 7, "unit": "MPa"}, Q_(7, "MPa"), {"value": 7000000.0, "unit": "Pa"}],
)
def test_pressure_field_accepts_string_dict_and_quantity(raw: object) -> None:
    m = _PressureModel(p=raw)  # type: ignore[arg-type]
    assert m.p.to("Pa").magnitude == pytest.approx(7.0e6)


@pytest.mark.parametrize("bare", [7, 7.0, "7", True])
def test_pressure_field_rejects_bare_numbers(bare: object) -> None:
    with pytest.raises(ValidationError, match="unit"):
        _PressureModel(p=bare)  # type: ignore[arg-type]


def test_pressure_field_rejects_wrong_dimension() -> None:
    with pytest.raises(ValidationError, match=r"\[pressure\]"):
        _PressureModel(p="300 K")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "bad",
    [
        {"value": 7},
        {"unit": "MPa"},
        {"value": 7, "unit": "MPa", "extra": 1},
        {"value": "x", "unit": "Pa"},
    ],
)
def test_pressure_field_rejects_malformed_dicts(bad: object) -> None:
    with pytest.raises(ValidationError):
        _PressureModel(p=bad)  # type: ignore[arg-type]


def test_pressure_field_rejects_unknown_unit() -> None:
    with pytest.raises(ValidationError, match="unit"):
        _PressureModel(p="7 megafoobars")  # type: ignore[arg-type]


def test_pressure_field_rejects_infinite() -> None:
    with pytest.raises(ValidationError, match="finite"):
        _PressureModel(p={"value": math.inf, "unit": "Pa"})  # type: ignore[arg-type]


def test_dimensionless_needs_explicit_unit() -> None:
    class M(BaseModel):
        ratio: Annotated[Quantity, QuantityAnnotation("[]")]

    assert M(ratio="2.5 dimensionless").ratio.magnitude == pytest.approx(2.5)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        M(ratio=2.5)  # type: ignore[arg-type]


def test_field_serializes_to_value_unit_dict_and_round_trips() -> None:
    m = _PressureModel(p="7 MPa")  # type: ignore[arg-type]
    dumped = m.model_dump(mode="json")
    assert dumped == {"p": {"value": 7.0, "unit": "megapascal"}}
    again = _PressureModel.model_validate_json(m.model_dump_json())
    assert again.p == m.p


def test_field_has_json_schema() -> None:
    schema = _PressureModel.model_json_schema()
    assert "p" in schema["properties"]


def test_untyped_quantity_field_accepts_any_dimension() -> None:
    assert _AnyQuantityModel(q="3 m/s").q.check("[velocity]")  # type: ignore[arg-type]


def test_length_alias_validates_length() -> None:
    class M(BaseModel):
        x: Length

    with pytest.raises(ValidationError):
        M(x="1 s")  # type: ignore[arg-type]


# --- round trips ----------------------------------------------------------------------------


def test_pickle_round_trip() -> None:
    q = Q_(7.0, "MPa")
    assert pickle.loads(pickle.dumps(q)) == q


_UNITS = ["Pa", "MPa", "bar", "psi", "m", "mm", "inch", "kg/s", "N", "kN", "m/s", "s", "kg"]


@given(
    value=st.floats(allow_nan=False, allow_infinity=False, min_value=-1e12, max_value=1e12),
    unit=st.sampled_from(_UNITS),
)
def test_dict_round_trip_property(value: float, unit: str) -> None:
    q = Q_(value, unit)
    back = quantity_from_dict(quantity_to_dict(q))
    assert back.units == q.units
    assert back.magnitude == q.magnitude


def test_integer_magnitudes_are_normalized_to_float() -> None:
    m = _PressureModel(p={"value": 7, "unit": "MPa"})  # type: ignore[arg-type]
    assert isinstance(m.p.magnitude, float)
    assert _PressureModel(p="7 MPa").p.magnitude.__class__ is float  # type: ignore[arg-type]
