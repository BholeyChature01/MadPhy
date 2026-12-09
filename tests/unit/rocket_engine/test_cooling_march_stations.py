"""Cooling march with a channel station table (per-segment channel geometry)."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from rocket_engine.cooling import _INPUTS, _inputs
from rocket_engine.cooling.coolant import coolant_for
from rocket_engine.cooling.march import ChannelStation, CoolingInputs, march, segment_geometry
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"

# Constant-channel march on the methalox example (68 bar inlet, rounded throat R/r_t 1.5) with
# the CuCrZr table, momentum term included (2026-12-09; before: sharp-corner contour):
SNAPSHOT_TWG_MAX = 964.5160397708426
SNAPSHOT_P_OUT = 4884257.016218506
SNAPSHOT_HEAT_LOAD = 956668.5636954653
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


def _hydrogen_steel(base: CoolingInputs, step: float) -> CoolingInputs:
    """LH2 in thin steel tubes (TN D-7207-like): low wall k, so the solver's lower bracket
    (T_wg = T_bulk) puts the coolant-side wall below 0 K."""
    st = (ChannelStation(0.0, N, 3.0e-3, 0.6e-3, 0.3e-3),)
    return dataclasses.replace(
        base, stations=st, coolant="H2(L)", material="aisi304", inlet_temperature=28.0,
        inlet_pressure=5.0e6, mass_flow=0.5, coolant_correlation="taylor", step=step,
    )  # fmt: skip


def test_taylor_hydrogen_thin_steel_wall_runs(base: CoolingInputs) -> None:
    r = march(_hydrogen_steel(base, 1.0e-3))
    assert np.all(np.isfinite(r.hot_wall_temperature))
    assert r.heat_load == pytest.approx(r.coolant_enthalpy_rise, rel=1e-6)


def test_taylor_entrance_term_bounded_below_its_x_over_d_range(base: CoolingInputs) -> None:
    # first segment at x/D << 2: Taylor's (T_w/T_b)^(1.59/(x/D)) would make h_c explode there;
    # the march holds x/D at 2 (range end), so the wall-to-bulk rise stays like Gnielinski's
    c = _hydrogen_steel(base, 0.1e-3)
    ty, gn = march(c), march(dataclasses.replace(c, coolant_correlation="gnielinski"))
    rise = (ty.coolant_wall_temperature - ty.coolant_temperature)[-1]
    rise_gn = (gn.coolant_wall_temperature - gn.coolant_temperature)[-1]
    assert rise > 0.3 * rise_gn


def test_momentum_term_constant_area_is_g2_times_specific_volume_change(
    base: CoolingInputs,
) -> None:
    # quasi-1D momentum, dp = -G dv: with constant G it sums to G^2 (1/rho_out - 1/rho_in)
    h2 = _hydrogen_steel(base, 1.0e-3)
    r_c = 2.0 * h2.throat_radius  # straight cylinder upstream of the throat: constant G
    c = dataclasses.replace(
        h2, wall_x=(-0.3, -0.05), wall_r=(r_c, r_c), coolant_correlation="gnielinski"
    )
    r = march(c)
    cool = coolant_for(c.coolant)
    rho = [
        cool.state(p, cool.enthalpy(t, p)).density
        for p, t in ((r.coolant_pressure[-1], r.coolant_temperature[-1]),
                     (r.coolant_pressure[0], r.coolant_temperature[0]))
    ]  # fmt: skip
    g = c.mass_flow / (N * r.channel_width[0] * r.channel_height[0])
    expected = g * g * (1.0 / rho[1] - 1.0 / rho[0])
    assert expected > 1.0e4  # hydrogen heats and expands: a real acceleration
    assert r.momentum_pressure_drop == pytest.approx(expected, rel=2e-2)
