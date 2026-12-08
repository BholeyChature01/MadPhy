"""Truncated annular aerospike: plug cut at a fraction of its length, flat base, no base thrust."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from madphy.core.provenance import NotComputed, Value
from rocket_engine.geometry import engine_parts
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

SPEC = Path(__file__).resolve().parents[3] / "examples" / "kerolox_5kN_aerospike" / "spec.json"


def _design(fraction: float | None) -> Any:
    data = json.loads(SPEC.read_text(encoding="utf-8"))
    if fraction is not None:
        data["nozzle"]["truncation_fraction"] = fraction
    return PLUGIN.design(RocketEngineSpec.model_validate(data))


def test_full_length_plug_is_unchanged() -> None:
    d = _design(None)
    assert "truncated_contour_x" not in d.card
    plug = next(p for p in engine_parts(d) if p.name == "plug")
    assert plug.r_out[-1] == pytest.approx(0.0, abs=1e-9)


def test_truncated_plug_has_a_flat_base_at_the_cut() -> None:
    full, cut = _design(None), _design(0.2)
    length = full.card["nozzle_length"].quantity.m_as("mm")
    x = cut.card["truncated_contour_x"].quantity.m_as("mm")
    r = cut.card["truncated_contour_r"].quantity.m_as("mm")
    assert x[-1] == pytest.approx(0.8 * length)
    assert r[-1] > 0 and cut.card["base_radius"].quantity.m_as("mm") == pytest.approx(r[-1])
    xf = full.card["nozzle_contour_x"].quantity.m_as("mm")
    rf = full.card["nozzle_contour_r"].quantity.m_as("mm")
    assert r[-1] == pytest.approx(float(np.interp(x[-1], xf, rf)))
    assert isinstance(cut.card["base_pressure"], NotComputed)
    assert "not estimated" in cut.card["base_pressure"].reason
    plug = next(p for p in engine_parts(cut) if p.name == "plug")
    assert plug.x[-1] - plug.x[0] == pytest.approx(0.8 * length, rel=1e-6)
    assert plug.r_out[-1] == pytest.approx(r[-1])
    assert isinstance(cut.card["truncation_fraction"], Value)


def test_truncation_fraction_must_be_below_one() -> None:
    with pytest.raises(Exception, match="truncation_fraction"):
        _design(1.0)
