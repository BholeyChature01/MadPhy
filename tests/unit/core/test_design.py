"""Tests for madphy.core.design."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from madphy.core.design import Design, TierClaim
from madphy.core.provenance import FlagSeverity, NotComputed, ProvenanceGraph
from madphy.core.units import Q_
from tests.fixtures.toy_plugin import PLUGIN, ToySpec


def _spec(**kw: object) -> ToySpec:
    data: dict[str, object] = {
        "schema_version": "1",
        "domain": "toy",
        "name": "t",
        "width": "2 m",
        "max_area": "10 m**2",
    }
    data.update(kw)
    return ToySpec.model_validate(data)


def test_start_flags_defaults() -> None:
    d = Design.start("toy", _spec())
    assert [f.subject for f in d.flags] == ["spec.height"]


def test_tier_claim_other_than_none_is_refused() -> None:
    with pytest.raises(ValidationError, match="evidence"):
        Design(plugin="toy", spec=_spec(), tier_claim=TierClaim.T0)


def test_card_values_must_be_in_graph() -> None:
    d = Design.start("toy", _spec())
    stray = ProvenanceGraph().spec_input("x", Q_(1.0, "m"))
    with pytest.raises(ValueError, match="not in the provenance graph"):
        d.put("x", stray)


def test_put_rejects_duplicate_keys() -> None:
    d = Design.start("toy", _spec())
    d.not_computed("a", "reason")
    with pytest.raises(ValueError, match="already set"):
        d.not_computed("a", "reason")


def test_toy_design_card() -> None:
    d = PLUGIN.design(_spec())
    area = d.card["area"]
    assert not isinstance(area, NotComputed)
    assert area.quantity.to("m**2").magnitude == pytest.approx(2.0)
    assert isinstance(d.card["perimeter"], NotComputed)


def test_all_flags_dedupes_and_sorts() -> None:
    d = PLUGIN.design(_spec())
    flags = d.all_flags()
    assert [f.subject for f in flags].count("spec.height") == 1
    sev = [f.severity for f in flags]
    order = [FlagSeverity.ERROR, FlagSeverity.WARNING, FlagSeverity.INFO]
    assert sev == sorted(sev, key=order.index)


def test_design_serializes_full_spec() -> None:
    d = PLUGIN.design(_spec())
    dumped = d.model_dump(mode="json")
    assert "max_area" in dumped["spec"]
