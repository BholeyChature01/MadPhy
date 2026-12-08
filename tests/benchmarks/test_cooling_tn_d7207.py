"""Coolant-side benchmark: the cooling march vs NASA TN D-7207 (LH2-cooled GH2/LOX tube chamber).

Records the error achieved (CLAUDE.md §9); no pass threshold is claimed (owner's decision,
2026-12-09). Ratios are predicted/measured: hot-gas wall temperature against the middle of the
Fig. 8 range bar; coolant temperature rise and static-pressure drop counted from the Table II
inlet state, so the ratio shows the model's error rather than the inlet value. The stored
"achieved" ratios are regression values: this test fails if the model output moves.
"""

from __future__ import annotations

import json
import math
from typing import Any

import numpy as np
import pytest

from madphy.core.units import Q_
from rocket_engine.benchmarks import CASES_DIR
from rocket_engine.cooling.march import ChannelStation, CoolingInputs, CoolingResult, march
from rocket_engine.thermochem import cea_rocket as cr

CASE: dict[str, Any] = json.loads(
    (CASES_DIR / "cooling" / "tn_d7207.json").read_text(encoding="utf-8")
)
CORRELATIONS = ("gnielinski", "taylor")
RUNS = CASE["runs"]["run"]
CM = 1e-2


def _run(run: int) -> dict[str, Any]:
    r = CASE["runs"]
    i = r["run"].index(run)
    return {key: values[i] for key, values in r.items() if isinstance(values, list)}


def _inputs(run: int, correlation: str) -> CoolingInputs:
    g, p, r = CASE["geometry"], CASE["propellants"], _run(run)
    a: dict[str, Any] = {
        "fuel_temperature": Q_(p["fuel_temperature_k"], "K"),
        "oxidizer_temperature": Q_(p["oxidizer_temperature_k"], "K"),
        "mixture_ratio": Q_(r["mixture_ratio"], ""),
        "chamber_pressure": Q_(r["chamber_pressure_mpa"], "MPa"),
        "fuel": p["fuel"],
        "oxidizer": p["oxidizer"],
    }
    perf = {**a, "area_ratio": Q_(4.64, ""), "chemistry": "equilibrium"}  # Table I exit
    t = r["tube_wall_cm"] * CM
    order = np.argsort(g["x_cm"])  # injector end first
    x = tuple(float(g["x_cm"][j]) * CM for j in order)
    stations = tuple(
        ChannelStation(
            x=float(g["x_cm"][j]) * CM,
            count=g["tube_count"],
            height=g["tube_height_cm"][j] * CM - 2.0 * t,
            rib_width=2.0 * t,
            liner_thickness=t,
        )
        for j in order
    )
    return CoolingInputs(
        wall_x=x,
        wall_r=tuple(float(g["chamber_diameter_cm"][j]) * CM / 2.0 for j in order),
        throat_radius=g["throat_diameter_cm"] * CM / 2.0,
        chamber_temperature=cr.CHAMBER_TEMPERATURE.at_area_ratio(**perf).m_as("K"),
        gamma=cr.THROAT_GAMMA.at_area_ratio(**perf).m,
        chamber_pressure=r["chamber_pressure_mpa"] * 1e6,
        c_star=cr.CHARACTERISTIC_VELOCITY.at_area_ratio(**perf).m_as("m/s"),
        viscosity=cr.CHAMBER_VISCOSITY(**a).m_as("Pa*s"),
        cp=cr.CHAMBER_CP_FROZEN(**a).m_as("J/(kg*K)"),
        prandtl=cr.CHAMBER_PRANDTL_FROZEN(**a).m,
        stations=stations,
        roughness=0.0,
        curvature_ratio=g["throat_curvature_ratio"],
        mass_flow=r["coolant_flow_kg_s"],
        inlet_temperature=r["coolant_inlet_temperature_k"],
        inlet_pressure=r["coolant_inlet_pressure_mpa"] * 1e6,
        coolant=p["coolant"],
        material="aisi304",
        coolant_correlation=correlation,  # type: ignore[arg-type]
    )


def _at(res: CoolingResult, values: np.ndarray, x_cm: float) -> float:
    return float(np.interp(x_cm * CM, res.x, values))


def _ratios(run: int, correlation: str) -> dict[str, list[float | None]]:
    """Predicted/measured ratios for one run (stations for run 91, outlet for every run)."""
    c = _inputs(run, correlation)
    res = march(c)
    assert math.isclose(res.coolant_enthalpy_rise, res.heat_load, rel_tol=1e-6)
    t_in, p_in = c.inlet_temperature, c.inlet_pressure / 1e6
    o = CASE["measured_outlet"]
    i = o["run"].index(run)
    p_out = o["pressure_mpa"][i]
    out: dict[str, list[float | None]] = {
        "outlet_temperature_rise": [
            (res.outlet_temperature - t_in) / (o["temperature_k"][i] - t_in)
        ],
        "outlet_pressure_drop": [
            None if p_out is None else (p_in - res.outlet_pressure / 1e6) / (p_in - p_out)
        ],
    }
    if run != 91:
        return out
    m = CASE["measured_run91"]
    tc, pc, tw = m["coolant_temperature"], m["coolant_pressure"], m["hot_wall_temperature"]
    out["coolant_temperature_rise"] = []
    for xs, ta, tb in zip(tc["x_cm"], tc["tube_a_k"], tc["tube_b_k"], strict=True):
        for x, *pair in zip(xs, ta, tb, strict=True):
            meas = float(np.mean([v for v in pair if v is not None]))
            out["coolant_temperature_rise"].append(
                (_at(res, res.coolant_temperature, x) - t_in) / (meas - t_in)
            )
    out["coolant_pressure_drop"] = [
        (p_in - _at(res, res.coolant_pressure, x) / 1e6) / (p_in - 0.5 * (a + b))
        for x, a, b in zip(pc["x_cm"], pc["tube_a_mpa"], pc["tube_b_mpa"], strict=True)
    ]
    out["hot_wall_temperature"] = [
        _at(res, res.hot_wall_temperature, x) / (0.5 * (lo + hi))
        for x, lo, hi in zip(tw["x_cm"], tw["low_k"], tw["high_k"], strict=True)
    ]
    return out


@pytest.mark.benchmark
@pytest.mark.parametrize("correlation", CORRELATIONS)
@pytest.mark.parametrize("run", RUNS)
def test_march_vs_tn_d7207(run: int, correlation: str) -> None:
    got = _ratios(run, correlation)
    for key, values in got.items():
        shown = ", ".join("n/a" if v is None else f"{v:.3f}" for v in values)
        print(f"run {run} {correlation:10s} {key}: {shown}")
    stored = CASE["achieved"].get(correlation, {}).get(str(run))
    assert stored is not None, f"no achieved values stored for run {run}, {correlation}"
    assert set(stored) == set(got)
    for key, values in got.items():
        assert [v is None for v in values] == [v is None for v in stored[key]], key
        assert [v for v in values if v is not None] == pytest.approx(
            [v for v in stored[key] if v is not None], rel=1e-6
        ), key
