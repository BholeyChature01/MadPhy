"""Toy domain plugin used to exercise the core pipeline end to end.

This is test scaffolding, NOT physics. Its only "model" is the area of a rectangle, cited to
the test suite. It exists so the core can be tested before any real domain plugin exists.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, ClassVar

from madphy.core.design import Design
from madphy.core.provenance import (
    Citation,
    Fidelity,
    ModelInfo,
    Source,
    SourceKind,
    ValidRange,
    get_model_info,
    model,
)
from madphy.core.spec import SpecBase
from madphy.core.units import Q_, Area, Length, Quantity
from madphy.core.verification import (
    CheckRegistry,
    Severity,
    bounds_check,
    margin_check,
)

TOY_CITATION = Citation(
    key="madphy-test-fixture",
    authors="MadPhy test suite",
    title="Test fixture: area of a rectangle (geometric definition, not a physical model)",
    year=2026,
)


@model(
    source=Source(kind=SourceKind.EQUATION, name="rectangle_area", citations=(TOY_CITATION,)),
    fidelity=Fidelity.L0,
    inputs={"width": "[length]", "height": "[length]"},
    output="[area]",
    assumptions=("perfect rectangle",),
    valid_ranges={"width": ValidRange(min=Q_(0.0, "m"), max=Q_(100.0, "m"))},
)
def rectangle_area(width: Quantity, height: Quantity) -> Quantity:
    return width * height


class ToySpec(SpecBase):
    DOMAIN: ClassVar[str] = "toy"
    SCHEMA_VERSION: ClassVar[str] = "1"

    width: Length
    height: Length = Q_(1.0, "m")
    max_area: Area


class ToyPlugin:
    name = "toy"
    spec_model: type[SpecBase] = ToySpec
    geometry_builder: Callable[..., Any] | None = None
    export_targets: Sequence[str] = ()

    def design(self, spec: SpecBase) -> Design:
        assert isinstance(spec, ToySpec)
        d = Design.start(self.name, spec)
        g = d.graph
        w = g.spec_input("width", spec.width, defaulted="width" not in spec.model_fields_set)
        h = g.spec_input("height", spec.height, defaulted="height" not in spec.model_fields_set)
        d.put("width", w)
        d.put("height", h)
        d.put("max_area", g.spec_input("max_area", spec.max_area))
        d.put("area", g.evaluate(rectangle_area, width=w, height=h))
        d.not_computed("perimeter", "toy plugin demonstrates an explicit not-computed entry")
        d.assumptions.append("toy domain for core testing only")
        return d

    def models(self) -> Sequence[ModelInfo]:
        return [get_model_info(rectangle_area)]

    def checks(self) -> CheckRegistry:
        return CheckRegistry(
            [
                bounds_check(
                    id="toy.area_positive",
                    value_key="area",
                    lo=Q_(0.0, "m**2"),
                    hi=None,
                    citations=(TOY_CITATION,),
                ),
                margin_check(
                    id="toy.area_below_max",
                    value_key="area",
                    limit="max_area",
                    kind="max",
                    severity=Severity.ERROR,
                    citations=(TOY_CITATION,),
                ),
            ]
        )


PLUGIN = ToyPlugin()
