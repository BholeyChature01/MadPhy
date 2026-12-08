"""Cooling march with a channel station table (per-segment channel geometry)."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from rocket_engine.cooling import _INPUTS, _inputs
from rocket_engine.cooling.march import ChannelStation, CoolingInputs, march, segment_geometry
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"

# Today's constant-channel march (commit 8c22b88) on the methalox example with the CuCrZr table:
SNAPSHOT_TWG_MAX = 954.2240297792803
SNAPSHOT_P_OUT = 4734729.87994975
SNAPSHOT_HEAT_LOAD = 927784.9779673285
H, RIB, TW, N = 1.0e-3, 1.0e-3, 0.8e-3, 80


@pytest.fixture(scope="module")
def base() -> CoolingInputs:
    data = json.loads((EXAMPLES / "methalox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    d = PLUGIN.design(RocketEngineSpec.model_validate(data))
    q: dict[str, Any] = {k: d.card[k].quantity for k in _INPUTS}
    return _inputs({**q, "fuel": "CH4(L)", "material": "cucrzr_lpbf_aged"})


def _with(base: CoolingInputs, *stations: ChannelStation) -> CoolingInputs:
    return dataclasses.replace(base, stations=stations)


def test_one_station_reproduces_constant_march(base: CoolingInputs) -> None:
    assert base.stations == (ChannelStation(0.0, N, H, RIB, TW),)
    r = march(base)
    assert float(r.hot_wall_temperature.max()) == pytest.approx(SNAPSHOT_TWG_MAX, rel=1e-12)
    assert r.outlet_pressure == pytest.approx(SNAPSHOT_P_OUT, rel=1e-12)
    assert r.heat_load == pytest.approx(SNAPSHOT_HEAT_LOAD, rel=1e-12)
    assert r.stations_held == 0


def test_two_equal_stations_equal_one_station(base: CoolingInputs) -> None:
    one = march(base)
    st = (ChannelStation(-0.2, N, H, RIB, TW), ChannelStation(0.2, N, H, RIB, TW))
    two = march(_with(base, *st))
    for f in ("hot_wall_temperature", "coolant_pressure", "channel_width", "channel_count"):
        np.testing.assert_allclose(getattr(two, f), getattr(one, f), rtol=1e-12)


def test_bifurcation_steps_count_at_station_x(base: CoolingInputs) -> None:
    st = (ChannelStation(-0.2, 40, H, RIB, TW), ChannelStation(0.0, 80, H, RIB, TW))
    r = march(_with(base, *st))
    assert set(r.channel_count[r.x < 0.0].tolist()) == {40}
    assert set(r.channel_count[r.x > 0.0].tolist()) == {80}


def test_linear_height_between_stations() -> None:
    st = (ChannelStation(-0.01, N, 1.0e-3, RIB, TW), ChannelStation(0.01, N, 2.0e-3, RIB, TW))
    count, height, rib, liner = segment_geometry(st, np.array([-0.02, 0.0, 0.005, 0.03]))
    np.testing.assert_allclose(height, [1.0e-3, 1.5e-3, 1.75e-3, 2.0e-3])
    assert count.tolist() == [N] * 4 and np.all(rib == RIB) and np.all(liner == TW)


def test_table_not_covering_wall_holds_end_values_and_counts(base: CoolingInputs) -> None:
    st = (ChannelStation(-0.01, N, H, RIB, TW), ChannelStation(0.01, N, 1.2e-3, RIB, TW))
    r = march(_with(base, *st))
    assert r.stations_held == int(np.sum((r.x < -0.01) | (r.x > 0.01))) > 0
    assert np.all(r.channel_height[r.x > 0.01] == 1.2e-3)


def test_energy_balance_with_stations(base: CoolingInputs) -> None:
    st = (ChannelStation(-0.05, 40, 1.5e-3, RIB, TW), ChannelStation(0.0, 80, 0.8e-3, 0.8e-3, TW))
    r = march(_with(base, *st))
    assert r.heat_load == pytest.approx(r.coolant_enthalpy_rise, rel=1e-3)


def test_taylor_option_runs_and_counts_out_of_range(base: CoolingInputs) -> None:
    gn = march(base)
    ty = march(dataclasses.replace(base, coolant_correlation="taylor"))
    assert ty.heat_load == pytest.approx(ty.coolant_enthalpy_rise, rel=1e-3)
    assert not np.allclose(ty.hot_wall_temperature, gn.hot_wall_temperature)
    # methane at T_w/T_b < 1.1 or x/D > 252 somewhere along a 0.3 m channel of D_h ~1 mm
    assert 0 < ty.correlation_out_of_range <= len(ty.x)
