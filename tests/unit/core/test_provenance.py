"""Code-verification tests for madphy.core.provenance (ADR-0002, hybrid provenance).

The models defined here are test fixtures, not physics. They are cited to the test suite itself.
"""

from __future__ import annotations

import json

import pint
import pytest
from pydantic import ValidationError

from madphy.core.errors import OutOfRangeError, ProvenanceError, UnitError
from madphy.core.provenance import (
    Citation,
    Fidelity,
    FlagSeverity,
    ModelInfo,
    NotComputed,
    ProvenanceGraph,
    RangePolicy,
    Source,
    SourceKind,
    Uncertainty,
    ValidRange,
    Value,
    get_model_info,
    model,
)
from madphy.core.units import Q_, Quantity

TEST_CITATION = Citation(
    key="madphy-test-fixture",
    authors="MadPhy test suite",
    title="Test fixture: arithmetic identity, not a physical model",
    year=2026,
)
TEST_SOURCE = Source(kind=SourceKind.EQUATION, name="rect_area", citations=(TEST_CITATION,))


@model(
    source=TEST_SOURCE,
    fidelity=Fidelity.L0,
    inputs={"width": "[length]", "height": "[length]"},
    output="[area]",
    assumptions=("rectangle",),
    valid_ranges={"width": ValidRange(min=Q_(0.0, "m"), max=Q_(10.0, "m"))},
)
def rect_area(width: Quantity, height: Quantity) -> Quantity:
    return width * height


@model(
    source=TEST_SOURCE,
    fidelity=Fidelity.L0,
    inputs={"x": "[length]"},
    output="[area]",
)
def wrong_output(x: Quantity) -> Quantity:
    return x  # declared [area] but returns [length]: a deliberate bug


@model(
    source=TEST_SOURCE,
    fidelity=Fidelity.L0,
    inputs={"x": "[length]"},
    options=("n",),
    output="[length]",
)
def scaled(x: Quantity, n: int) -> Quantity:
    return x * n


# --- Citation / Source ----------------------------------------------------------------------


def test_equation_source_requires_citation() -> None:
    with pytest.raises(ValidationError, match="citation"):
        Source(kind=SourceKind.EQUATION, name="uncited")


def test_citation_requires_nonempty_fields() -> None:
    with pytest.raises(ValidationError):
        Citation(key="", authors="x", title="y")


def test_library_source_captures_installed_version() -> None:
    src = Source.from_library("pint", function="UnitRegistry")
    assert src.kind is SourceKind.LIBRARY
    assert src.library == "pint"
    assert src.library_version == pint.__version__


def test_library_source_unknown_package_fails() -> None:
    with pytest.raises(ProvenanceError, match="not installed"):
        Source.from_library("definitely-not-a-package-xyz", function="f")


def test_citation_short_text() -> None:
    c = Citation(
        key="k",
        authors="Sutton, G. P.; Biblarz, O.",
        title="Rocket Propulsion Elements",
        year=2017,
        locator="Eq. 3-25",
    )
    assert "Sutton" in c.short() and "2017" in c.short() and "Eq. 3-25" in c.short()


# --- Uncertainty / ValidRange ---------------------------------------------------------------


def test_uncertainty_default_is_explicitly_unquantified() -> None:
    u = Uncertainty()
    assert u.kind == "unquantified"
    assert u.describe() == "unquantified"


def test_relative_uncertainty_needs_basis_and_positive_value() -> None:
    assert Uncertainty.relative(0.05, basis="test").rel == 0.05
    with pytest.raises(ValidationError):
        Uncertainty(kind="relative", rel=0.05)
    with pytest.raises(ValidationError):
        Uncertainty.relative(-0.1, basis="test")


def test_valid_range_contains_and_dimension_consistency() -> None:
    r = ValidRange(min=Q_(1.0, "m"), max=Q_(2.0, "m"))
    assert r.contains(Q_(150.0, "cm"))
    assert not r.contains(Q_(3.0, "m"))
    with pytest.raises(ValidationError):
        ValidRange(min=Q_(1.0, "m"), max=Q_(2.0, "s"))
    with pytest.raises(ValidationError):
        ValidRange(min=Q_(2.0, "m"), max=Q_(1.0, "m"))


# --- @model decorator -----------------------------------------------------------------------


def test_model_attaches_info() -> None:
    info = get_model_info(rect_area)
    assert isinstance(info, ModelInfo)
    assert info.fidelity is Fidelity.L0
    assert info.inputs == {"width": "[length]", "height": "[length]"}
    assert info.source.citations[0].key == "madphy-test-fixture"


def test_model_direct_call_returns_plain_quantity() -> None:
    a = rect_area(Q_(2.0, "m"), Q_(300.0, "cm"))
    assert a.to("m**2").magnitude == pytest.approx(6.0)


def test_model_rejects_wrong_input_dimension() -> None:
    with pytest.raises(UnitError, match="width"):
        rect_area(Q_(2.0, "s"), Q_(1.0, "m"))


def test_model_rejects_bare_float_input() -> None:
    with pytest.raises(UnitError, match="height"):
        rect_area(Q_(2.0, "m"), 1.0)  # type: ignore[arg-type]


def test_model_checks_output_dimension() -> None:
    with pytest.raises(UnitError, match="output"):
        wrong_output(Q_(1.0, "m"))


def test_model_direct_call_raises_out_of_range() -> None:
    with pytest.raises(OutOfRangeError, match="width"):
        rect_area(Q_(11.0, "m"), Q_(1.0, "m"))


def test_model_requires_every_parameter_declared() -> None:
    with pytest.raises(ProvenanceError, match="undeclared"):

        @model(
            source=TEST_SOURCE, fidelity=Fidelity.L0, inputs={"x": "[length]"}, output="[length]"
        )
        def f(x: Quantity, y: Quantity) -> Quantity:
            return x

    with pytest.raises(ProvenanceError, match="not a parameter"):

        @model(
            source=TEST_SOURCE,
            fidelity=Fidelity.L0,
            inputs={"x": "[length]", "z": "[length]"},
            output="[length]",
        )
        def g(x: Quantity) -> Quantity:
            return x


def test_model_requires_equation_or_library_source() -> None:
    with pytest.raises(ProvenanceError, match="EQUATION or LIBRARY"):

        @model(
            source=Source(kind=SourceKind.SPEC_INPUT, name="s"),
            fidelity=Fidelity.L0,
            inputs={"x": "[length]"},
            output="[length]",
        )
        def f(x: Quantity) -> Quantity:
            return x


def test_get_model_info_on_plain_function_fails() -> None:
    def plain(x: Quantity) -> Quantity:
        return x

    with pytest.raises(ProvenanceError):
        get_model_info(plain)


# --- Value / ProvenanceGraph ----------------------------------------------------------------


def _graph_with_inputs(width: str = "2 m") -> tuple[ProvenanceGraph, Value, Value]:
    g = ProvenanceGraph()
    w = g.spec_input("width", Q_(width))
    h = g.spec_input("height", Q_("3 m"), defaulted=True)
    return g, w, h


def test_spec_inputs_are_recorded_with_kind() -> None:
    _, w, h = _graph_with_inputs()
    assert w.provenance.source.kind is SourceKind.SPEC_INPUT
    assert h.provenance.source.kind is SourceKind.DEFAULT
    assert w.provenance.fidelity is None
    assert any(f.code == "DEFAULT_USED" for f in h.provenance.flags)


def test_evaluate_links_parents_and_records_provenance() -> None:
    g, w, h = _graph_with_inputs()
    a = g.evaluate(rect_area, width=w, height=h)
    assert a.quantity.to("m**2").magnitude == pytest.approx(6.0)
    assert a.provenance.inputs == {"width": w.id, "height": h.id}
    assert a.provenance.fidelity is Fidelity.L0
    assert a.provenance.assumptions == ("rectangle",)
    assert a.provenance.uncertainty.kind == "unquantified"
    assert g.ancestors(a.id) == {w.id, h.id}


def test_evaluate_requires_values_not_bare_quantities() -> None:
    g, w, _ = _graph_with_inputs()
    with pytest.raises(ProvenanceError, match="height"):
        g.evaluate(rect_area, width=w, height=Q_(1.0, "m"))  # type: ignore[arg-type]


def test_evaluate_rejects_parent_not_in_graph() -> None:
    g, w, _ = _graph_with_inputs()
    other = ProvenanceGraph().spec_input("height", Q_("1 m"))
    with pytest.raises(ProvenanceError, match="not in this graph"):
        g.evaluate(rect_area, width=w, height=other)


def test_evaluate_records_options() -> None:
    g, w, _ = _graph_with_inputs()
    v = g.evaluate(scaled, x=w, n=3)
    assert v.provenance.options == {"n": 3}
    assert v.quantity.to("m").magnitude == pytest.approx(6.0)


def test_out_of_range_policy_raise() -> None:
    g, w, h = _graph_with_inputs(width="11 m")
    with pytest.raises(OutOfRangeError):
        g.evaluate(rect_area, width=w, height=h)


def test_out_of_range_policy_flag() -> None:
    g, w, h = _graph_with_inputs(width="11 m")
    a = g.evaluate(rect_area, policy=RangePolicy.FLAG, width=w, height=h)
    flags = [f for f in a.provenance.flags if f.code == "OUT_OF_RANGE"]
    assert len(flags) == 1
    assert flags[0].severity is FlagSeverity.WARNING
    assert "width" in flags[0].message
    assert a in [v for v in g.values()]
    assert any(f.code == "OUT_OF_RANGE" for f in g.flags())


def test_ids_are_deterministic() -> None:
    g1, w1, h1 = _graph_with_inputs()
    g2, w2, h2 = _graph_with_inputs()
    assert (
        g1.evaluate(rect_area, width=w1, height=h1).id
        == g2.evaluate(rect_area, width=w2, height=h2).id
    )


def test_ids_change_when_inputs_change() -> None:
    g1, w1, h1 = _graph_with_inputs("2 m")
    g2, w2, h2 = _graph_with_inputs("2.5 m")
    assert w1.id != w2.id
    assert (
        g1.evaluate(rect_area, width=w1, height=h1).id
        != g2.evaluate(rect_area, width=w2, height=h2).id
    )


def test_constant_values_need_a_source_note() -> None:
    g = ProvenanceGraph()
    c = g.constant("g0", Q_(9.80665, "m/s**2"), note="scipy.constants.g")
    assert c.provenance.source.kind is SourceKind.CONSTANT
    with pytest.raises(ValidationError):
        Source(kind=SourceKind.CONSTANT, name="g0")


def test_graph_json_round_trip() -> None:
    g, w, h = _graph_with_inputs()
    a = g.evaluate(rect_area, width=w, height=h)
    text = g.model_dump_json()
    back = ProvenanceGraph.model_validate_json(text)
    assert back.get(a.id) == a
    assert [v.id for v in back.values()] == [v.id for v in g.values()]
    json.loads(text)  # valid JSON


def test_graph_rejects_tampered_id_on_load() -> None:
    g, _, _ = _graph_with_inputs()
    data = json.loads(g.model_dump_json())
    data["nodes"][0]["quantity"]["value"] = 999.0
    with pytest.raises(ValidationError, match="id"):
        ProvenanceGraph.model_validate(data)


# --- NotComputed ----------------------------------------------------------------------------


def test_not_computed_requires_reason_and_serializes() -> None:
    nc = NotComputed(reason="needs CEA (Phase 1)", missing=("Tc",))
    assert NotComputed.model_validate_json(nc.model_dump_json()) == nc
    with pytest.raises(ValidationError):
        NotComputed(reason="   ")
