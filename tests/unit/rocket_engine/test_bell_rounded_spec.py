"""Spec ``nozzle.throat_curvature_ratio``: the rounded-throat bell through design and checks."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from madphy.core.errors import SpecError
from madphy.core.provenance import Value, get_model_info
from madphy.core.verification import CheckStatus, run_checks
from rocket_engine.nozzle.bell import ROUNDED_BELL_MODELS
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
KEROLOX = json.loads((EXAMPLES / "kerolox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))


def _data(nozzle_ratio: float | None, cooling_ratio: float | None, cooled: bool = True) -> Any:
    data = copy.deepcopy(KEROLOX)
    data.pop("assembly", None)
    noz = data["nozzle"]
    noz.pop("throat_curvature_ratio", None)
    noz["cooling"].pop("throat_curvature_ratio", None)
    if nozzle_ratio is not None:
        noz["throat_curvature_ratio"] = nozzle_ratio
    if cooling_ratio is not None:
        noz["cooling"]["throat_curvature_ratio"] = cooling_ratio
    if not cooled:
        del noz["cooling"]
    return data


def _check(d: Any, name: str) -> Any:
    report = run_checks(d, PLUGIN.checks())
    return next(r for r in report.results if r.check_id == f"rocket_engine.{name}")


def test_ratios_must_agree() -> None:
    with pytest.raises(ValidationError, match="must be equal"):
        RocketEngineSpec.model_validate(_data(1.5, 2.0))


def test_cooled_bell_needs_a_ratio() -> None:
    with pytest.raises(ValidationError, match="throat_curvature_ratio"):
        RocketEngineSpec.model_validate(_data(None, None))


def test_equal_ratios_are_accepted() -> None:
    RocketEngineSpec.model_validate(_data(1.5, 1.5))


@pytest.fixture(scope="module")
def rounded() -> Any:
    return PLUGIN.design(RocketEngineSpec.model_validate(_data(1.5, None, cooled=False)))


def test_rounded_bell_starts_level_and_keeps_the_sized_exit_area(rounded: Any) -> None:
    r = rounded.card["nozzle_contour_r"].quantity.m_as("m")
    x = rounded.card["nozzle_contour_x"].quantity.m_as("m")
    rt = rounded.card["throat_radius"].quantity.m_as("m")
    assert x[0] == 0.0 and r[0] == pytest.approx(rt, rel=1e-12)
    assert (r[1] - r[0]) / (x[1] - x[0]) < 0.05  # level at the throat, not a corner
    ratio = rounded.card["nozzle_start_line_mass_ratio"]
    assert isinstance(ratio, Value) and 0.97 < ratio.quantity.m < 1.0
    assert _check(rounded, "nozzle_contour_mass_conservation").status is CheckStatus.PASS


def test_rounded_bell_cites_sauer() -> None:
    info = get_model_info(ROUNDED_BELL_MODELS["nozzle_length"])
    assert any("1147" in (c.publisher or "") for c in info.source.citations)
    assert "throat_curvature_ratio" in info.inputs


def test_sauer_range_warns_below_the_compared_ratios(rounded: Any) -> None:
    assert _check(rounded, "sauer_start_line_range").status is CheckStatus.WARN
    gentle = PLUGIN.design(RocketEngineSpec.model_validate(_data(4.0, None, cooled=False)))
    assert _check(gentle, "sauer_start_line_range").status is CheckStatus.PASS


def test_legacy_cooling_only_ratio_keeps_the_corner() -> None:
    d = PLUGIN.design(RocketEngineSpec.model_validate(_data(None, 1.5)))
    assert "nozzle_start_line_mass_ratio" not in d.card
    assert d.card["throat_curvature_ratio"].quantity.m == 1.5  # Bartz still gets it
    assert _check(d, "sauer_start_line_range").status is CheckStatus.NOT_APPLICABLE


def test_unreachable_ratio_is_a_spec_error_naming_the_field() -> None:
    # R 1.0 already over-expands the axis past this engine's M_e ~2.5: a clean input error
    with pytest.raises(SpecError, match="throat_curvature_ratio"):
        PLUGIN.design(RocketEngineSpec.model_validate(_data(1.0, None, cooled=False)))
