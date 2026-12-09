"""Spec ``nozzle.cooling.stations``: varying and bifurcating channels through design and checks."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from madphy.core.errors import GeometryError
from madphy.core.provenance import Value
from madphy.core.verification import CheckStatus, run_checks
from rocket_engine.geometry import engine_parts
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec
from rocket_engine.structure import liner_rib_span_stress

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
KEROLOX = json.loads((EXAMPLES / "kerolox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
CONSTANT = ("channel_count", "channel_height", "rib_width", "liner_thickness")


def _st(x: str, rib: str = "1.0 mm", liner: str = "0.9 mm", n: int = 121) -> dict[str, Any]:
    return {
        "x": x,
        "channel_count": n,
        "channel_height": "0.53 mm",
        "rib_width": rib,
        "liner_thickness": liner,
    }


def _spec(stations: list[dict[str, Any]], keep_constant: bool = False) -> RocketEngineSpec:
    data = copy.deepcopy(KEROLOX)
    cooling = data["nozzle"]["cooling"]
    if not keep_constant:
        for key in CONSTANT:
            del cooling[key]
    cooling["stations"] = stations
    return RocketEngineSpec.model_validate(data)


@pytest.fixture(scope="module")
def constant() -> Any:
    return PLUGIN.design(RocketEngineSpec.model_validate(KEROLOX))


def _v(d: Any, key: str) -> Any:
    v = d.card[key]
    assert isinstance(v, Value), (key, v)
    return v.quantity


def test_spec_rejects_both_sources() -> None:
    with pytest.raises(ValidationError, match="either"):
        _spec([_st("-200 mm"), _st("200 mm")], keep_constant=True)


def test_spec_rejects_unsorted_stations() -> None:
    with pytest.raises(ValidationError, match="strictly increasing x"):
        _spec([_st("200 mm"), _st("-200 mm")])


def test_spec_rejects_single_station() -> None:
    with pytest.raises(ValidationError, match=">= 2 stations"):
        _spec([_st("0 mm")])


def test_spec_rejects_neither_source() -> None:
    data = copy.deepcopy(KEROLOX)
    del data["nozzle"]["cooling"]["channel_count"]
    with pytest.raises(ValidationError, match="either"):
        RocketEngineSpec.model_validate(data)


def test_equal_stations_give_same_card_as_constant(constant: Any) -> None:
    d = PLUGIN.design(_spec([_st("-200 mm"), _st("200 mm")]))
    for key in ("max_hot_wall_temperature", "coolant_pressure_drop", "rib_width", "channel_count"):
        a, b = _v(d, key).to_base_units().m, _v(constant, key).to_base_units().m
        assert a == pytest.approx(b, rel=1e-12), key
    for key in ("liner_stress_profile", "jacket_hoop_stress_profile", "liner_thickness_profile"):
        np.testing.assert_allclose(_v(d, key).m, _v(constant, key).m, rtol=1e-12)
    assert not run_checks(d, PLUGIN.checks()).failures()
    engine_parts(d)  # equal stations still build


def test_narrow_throat_station_changes_throat_scalar_and_profile() -> None:
    d = PLUGIN.design(_spec([_st("-200 mm"), _st("0 mm", rib="0.8 mm"), _st("200 mm")]))
    assert _v(d, "rib_width").m_as("mm") == pytest.approx(0.8)
    rib = _v(d, "rib_width_profile").m_as("mm")
    assert rib.min() == pytest.approx(0.8, abs=0.01) and rib.max() == pytest.approx(1.0)


def test_channel_width_positive_fails_off_throat() -> None:
    sts = [_st("-200 mm"), _st("30 mm"), _st("40 mm", rib="3 mm"), _st("50 mm"), _st("200 mm")]
    d = PLUGIN.design(_spec(sts))
    (r,) = [
        r
        for r in run_checks(d, PLUGIN.checks()).results
        if r.check_id.endswith("channel_width_positive")
    ]
    assert r.status is CheckStatus.FAIL
    assert "x = 3" in r.message or "x = 4" in r.message, r.message


def test_structure_uses_per_segment_liner_thickness() -> None:
    d = PLUGIN.design(_spec([_st("-200 mm"), _st("0 mm"), _st("10 mm", liner="1.2 mm")]))
    x = _v(d, "cooling_station_x").m_as("mm")
    liner = _v(d, "liner_thickness_profile").m_as("mm")
    assert np.all(liner[x > 10.0] == pytest.approx(1.2))
    keys = (
        "coolant_pressure_profile",
        "gas_static_pressure_profile",
        "channel_width_profile",
        "hot_wall_temperature_profile",
        "coolant_wall_temperature_profile",
        "elastic_modulus",
        "poisson_ratio",
    )
    expect = liner_rib_span_stress(
        **{k: _v(d, k) for k in keys},
        liner_thickness=_v(d, "liner_thickness_profile"),
        thermal_expansion=_v(d, "thermal_expansion_profile"),
    )
    np.testing.assert_allclose(_v(d, "liner_stress_profile").m, expect.m, rtol=1e-12)


def test_geometry_refuses_varying_stations() -> None:
    d = PLUGIN.design(_spec([_st("-200 mm"), _st("0 mm", rib="0.8 mm"), _st("200 mm")]))
    with pytest.raises(GeometryError, match="varying cooling stations"):
        engine_parts(d)


def test_assembly_with_varying_stations_fails_loudly() -> None:
    """The AM checks cannot run without the layout, so the design must not pass silently."""
    d = PLUGIN.design(_spec([_st("-200 mm"), _st("0 mm", rib="0.8 mm"), _st("200 mm")]))
    failed = {r.check_id.split(".")[-1]: r for r in run_checks(d, PLUGIN.checks()).failures()}
    assert "assembly_features_fit" in failed
    assert "varying cooling stations" in failed["assembly_features_fit"].message
