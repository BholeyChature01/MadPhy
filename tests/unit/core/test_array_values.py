"""List-valued results (1-D arrays): contours and curves carry provenance like scalars."""

from __future__ import annotations

import json

import numpy as np
import pytest
from pydantic import BaseModel, ValidationError

from madphy.core.design import Design
from madphy.core.errors import UnitError, VerificationError
from madphy.core.provenance import Fidelity, ProvenanceGraph, Value, model
from madphy.core.units import Q_, Length, Quantity, quantity_from_dict, quantity_to_dict
from madphy.core.verification import Severity, bounds_check, margin_check
from madphy.report.markdown import _fmt
from tests.unit.core.test_provenance import TEST_CITATION, TEST_SOURCE


@model(source=TEST_SOURCE, fidelity=Fidelity.L0, inputs={"x": "[length]"}, output="[length]")
def ramp(x: Quantity) -> Quantity:
    return x * np.linspace(0.0, 1.0, 5)


def test_array_quantity_dict_round_trip() -> None:
    q = Q_(np.array([0.0, 1.5, 3.0]), "m")
    d = quantity_to_dict(q)
    assert d == {"value": [0.0, 1.5, 3.0], "unit": "meter"}
    back = quantity_from_dict(d)
    assert np.array_equal(back.m_as("m"), [0.0, 1.5, 3.0])


def test_two_dimensional_arrays_rejected() -> None:
    with pytest.raises(UnitError):
        quantity_to_dict(Q_(np.zeros((2, 2)), "m"))


def test_empty_or_non_numeric_lists_rejected() -> None:
    for bad in ([], [1.0, "x"], [True]):
        with pytest.raises(UnitError):
            quantity_from_dict({"value": bad, "unit": "m"})


def test_spec_fields_stay_scalar() -> None:
    class S(BaseModel):
        x: Length

    with pytest.raises(ValidationError):
        S(x={"value": [1.0, 2.0], "unit": "m"})  # type: ignore[arg-type]


def test_array_value_content_id_round_trips_through_json() -> None:
    g = ProvenanceGraph()
    v = g.evaluate(ramp, x=g.spec_input("x", Q_(2.0, "m")))
    assert np.allclose(v.quantity.m_as("m"), [0.0, 0.5, 1.0, 1.5, 2.0])
    text = json.dumps(v.model_dump(mode="json"))
    back = Value.model_validate(json.loads(text))
    assert back.id == v.id
    assert np.array_equal(back.quantity.m_as("m"), v.quantity.m_as("m"))


def test_report_formats_arrays_as_summary() -> None:
    g = ProvenanceGraph()
    v = g.evaluate(ramp, x=g.spec_input("x", Q_(2.0, "m")))
    assert _fmt(v) == "5 points, 0 to 2 m"


def _design_with_array() -> Design:
    d = Design.model_construct(card={}, graph=ProvenanceGraph())  # type: ignore[call-arg]
    v = d.graph.evaluate(ramp, x=d.graph.spec_input("x", Q_(2.0, "m")))
    d.card["r"] = v
    return d


def test_scalar_checks_refuse_arrays() -> None:
    d = _design_with_array()
    b = bounds_check(id="b", value_key="r", lo=Q_(0, "m"), hi=None, citations=(TEST_CITATION,))
    m = margin_check(id="m", value_key="r", limit=Q_(3, "m"), kind="max", severity=Severity.ERROR)
    for check in (b, m):
        with pytest.raises(VerificationError, match="list-valued"):
            check.fn(d)


def test_settings_need_a_note_and_may_be_lists() -> None:
    g = ProvenanceGraph()
    v = g.setting("grid", Q_(np.linspace(0, 1, 3), "atm"), note="evaluation grid")
    assert v.provenance.source.note == "evaluation grid"
    with pytest.raises(ValidationError):
        g.setting("grid2", Q_(1.0, "atm"), note=" ")
