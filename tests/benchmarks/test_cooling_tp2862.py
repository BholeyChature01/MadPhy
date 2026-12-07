"""Gas-side benchmark: Bartz throat h_g vs NASA TP-2862 Fig. 10 (LOX/RP-1 calorimeter).

Records the error achieved (CLAUDE.md §9); no pass threshold is claimed. The stored ratios in
the case file are regression values: this test fails if the model output moves.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from madphy.core.units import Q_
from rocket_engine.benchmarks import CASES_DIR
from rocket_engine.cooling import correlations as k
from rocket_engine.thermochem import cea_rocket as cr

CASE = json.loads((CASES_DIR / "cooling" / "tp2862_short.json").read_text(encoding="utf-8"))


def _bartz_band(of: float) -> tuple[float, float]:
    c = CASE["conditions"]
    a: dict[str, Any] = {
        "fuel_temperature": Q_(c["fuel_temperature_k"], "K"),
        "oxidizer_temperature": Q_(c["oxidizer_temperature_k"], "K"),
        "mixture_ratio": Q_(of, ""),
        "chamber_pressure": Q_(c["chamber_pressure_mpa"], "MPa"),
        "fuel": c["fuel"],
        "oxidizer": c["oxidizer"],
    }
    perf = {**a, "area_ratio": Q_(4.0, ""), "chemistry": "equilibrium"}  # exit irrelevant here
    tc = cr.CHAMBER_TEMPERATURE.at_area_ratio(**perf).m_as("K")
    gamma = cr.THROAT_GAMMA.at_area_ratio(**perf).m
    hg = [
        k.bartz(
            throat_diameter=c["throat_diameter_cm"] / 100,
            curvature_ratio=rc,
            viscosity=cr.CHAMBER_VISCOSITY(**a).m_as("Pa*s"),
            cp=cr.CHAMBER_CP_FROZEN(**a).m_as("J/(kg*K)"),
            prandtl=cr.CHAMBER_PRANDTL_FROZEN(**a).m,
            chamber_pressure=c["chamber_pressure_mpa"] * 1e6,
            c_star=cr.CHARACTERISTIC_VELOCITY.at_area_ratio(**perf).m_as("m/s"),
            area_ratio=1.0,
            sigma=k.bartz_sigma(wall_to_stagnation=tw / tc, mach=1.0, gamma=gamma),
        )
        / 1e4  # W/(cm^2 K)
        for rc in (1.0, 2.0)
        for tw in (500.0, 1000.0)
    ]
    return min(hg), max(hg)


@pytest.mark.benchmark
@pytest.mark.parametrize("i", range(4))
def test_bartz_throat_hg_vs_tp2862(i: int) -> None:
    pub, got = CASE["published_hg_w_cm2k"], CASE["achieved"]
    lo, hi = _bartz_band(pub["mixture_ratio"][i])
    for key in ("soot_free", "soot_coated"):
        ratio = (lo / pub[key][i], hi / pub[key][i])
        print(f"O/F {pub['mixture_ratio'][i]}: Bartz/{key} = {ratio[0]:.3f}-{ratio[1]:.3f}")
        assert ratio == pytest.approx(tuple(got[f"vs_{key}"][i]), abs=1e-3)
