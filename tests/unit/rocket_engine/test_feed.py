"""Pressure-fed budget: the schedule sums (SP-125 Table 3-3) and the tank-pressure check."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from madphy.core.provenance import NotComputed
from madphy.core.units import Q_
from madphy.core.verification import CheckStatus, run_checks
from rocket_engine.feed import tank_pressure
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
INJ = {
    "type": "triplet_ofo",
    "element_count": 12,
    "fuel_pressure_drop": "4 bar",
    "oxidizer_pressure_drop": "4 bar",
    "fuel_discharge_coefficient": 0.75,
    "oxidizer_discharge_coefficient": 0.75,
}
FEED = {
    "fuel_line_pressure_drop": "3 bar",
    "oxidizer_line_pressure_drop": "2 bar",
    "fuel_tank_pressure_limit": "75 bar",  # as the example
    "oxidizer_tank_pressure_limit": "35 bar",
}


def _design(cooled: bool = True, **feed: Any) -> Any:
    data = json.loads((EXAMPLES / "methalox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    data |= {"injector": INJ, "feed": {**FEED, **feed}}
    if not cooled:
        del data["nozzle"]["cooling"], data["assembly"]
    return PLUGIN.design(RocketEngineSpec.model_validate(data))


def _status(d: Any) -> CheckStatus:
    r = run_checks(d, PLUGIN.checks()).results
    return next(x.status for x in r if x.check_id.endswith("tank_pressure_budget"))


def test_tank_pressure_is_one_schedule_step() -> None:
    p = tank_pressure(downstream_pressure=Q_(24, "bar"), line_pressure_drop=Q_(3, "bar"))
    assert p.m_as("bar") == pytest.approx(27.0)


def test_cooled_fuel_tank_feeds_the_jacket_and_oxidizer_feeds_its_manifold() -> None:
    d = _design()
    bar = {k: d.card[k].quantity.m_as("bar") for k in (
        "fuel_tank_pressure", "coolant_inlet_pressure",
        "oxidizer_tank_pressure", "oxidizer_manifold_pressure",
    )}  # fmt: skip
    assert bar["fuel_tank_pressure"] == pytest.approx(bar["coolant_inlet_pressure"] + 3)
    assert bar["oxidizer_tank_pressure"] == pytest.approx(bar["oxidizer_manifold_pressure"] + 2)
    assert _status(d) == CheckStatus.PASS


def test_uncooled_fuel_tank_feeds_its_manifold() -> None:
    d = _design(cooled=False)
    fuel = d.card["fuel_tank_pressure"].quantity.m_as("bar")
    assert fuel == pytest.approx(d.card["fuel_manifold_pressure"].quantity.m_as("bar") + 3)


def test_tank_limit_check_trips() -> None:
    assert _status(_design(fuel_tank_pressure_limit="60 bar")) == CheckStatus.FAIL


def test_feed_without_injector_is_not_computed() -> None:
    data = json.loads((EXAMPLES / "methalox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    data["feed"] = FEED
    del data["injector"], data["assembly"]
    d = PLUGIN.design(RocketEngineSpec.model_validate(data))
    assert isinstance(d.card["feed"], NotComputed)
    assert _status(d) == CheckStatus.NOT_APPLICABLE
