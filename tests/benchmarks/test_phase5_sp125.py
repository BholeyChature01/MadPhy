"""Phase 5 benchmarks: SP-125 worked examples (injector, structure, feed) and the CEA FAC ratio.

Known answers (SP-125's own arithmetic: hole diameters, momentum ratio, stress terms, pressure
schedule) must reproduce within the book's rounding. Model comparisons (CoolProp densities vs
the book's fixed densities; CEA finite-area combustor vs Table 3-3) record the error achieved
(CLAUDE.md §9): the stored values are regressions, no pass threshold is claimed.
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pytest

from madphy.core.units import Q_
from rocket_engine import injector as inj
from rocket_engine.benchmarks import CASES_DIR
from rocket_engine.cooling.coolant import CP
from rocket_engine.feed import tank_pressure
from rocket_engine.injector.orifice import orifice_mass_flux
from rocket_engine.structure import liner_stress
from rocket_engine.thermochem import cea_rocket as cr

pytestmark = pytest.mark.benchmark


def _case(folder: str, name: str) -> Any:
    return json.loads((CASES_DIR / folder / name).read_text(encoding="utf-8"))


INJ = _case("injector", "sp125_sc4_8.json")
STR = _case("structure", "sp125_sc4_4.json")
FEED = _case("feed", "sp125_table3_3.json")


@pytest.mark.parametrize("c", INJ["cases"], ids=lambda c: c["name"])
def test_orifice_area_vs_sp125_sample_calc_4_8(c: dict[str, Any]) -> None:
    pm, pd = Q_(c["manifold_psia"], "psi").m_as("Pa"), Q_(c["chamber_psia"], "psi").m_as("Pa")
    h = float(CP.PropsSI("H", "T", c["temperature_k"], "P", pm, c["fluid"]))
    flow = orifice_mass_flux(c["fluid"], pm, h, pd, c["cd"])
    area = Q_(c["mass_flow_lb_s"], "lb/s").m_as("kg/s") / flow.mass_flux
    ratio = area / Q_(c["book_area_in2"], "inch**2").m_as("m**2")
    print(f"{c['name']}: area MadPhy/SP-125 = {ratio:.4f}")
    assert not flow.choked
    assert ratio == pytest.approx(INJ["achieved"]["area_ratio"][c["name"]], abs=5e-4)


@pytest.mark.parametrize("c", INJ["cases"][:2], ids=lambda c: c["name"])
def test_hole_diameter_and_velocity_known_answers(c: dict[str, Any]) -> None:
    # SP-125's own arithmetic through MadPhy's models: d = sqrt(4 A / (pi n)), V = m / (rho A).
    d = inj.hole_diameter(
        injection_area=Q_(c["book_area_in2"], "inch**2"), hole_count=Q_(c["holes"], "")
    )
    assert d.m_as("inch") == pytest.approx(c["book_hole_diameter_in"], abs=0.0015)
    v = Q_(c["mass_flow_lb_s"], "lb/s") / (
        Q_(c["book_density_lb_ft3"], "lb/ft**3") * Q_(c["book_area_in2"], "inch**2")
    )
    assert v.m_as("ft/s") == pytest.approx(c["book_velocity_ft_s"], abs=0.5)


def test_momentum_ratio_known_answer() -> None:
    ox, fu = INJ["cases"][0], INJ["cases"][1]
    rm = inj.momentum_ratio(
        oxidizer_mass_flow=Q_(ox["mass_flow_lb_s"], "lb/s"),
        oxidizer_injection_velocity=Q_(ox["book_velocity_ft_s"], "ft/s"),
        fuel_mass_flow=Q_(fu["mass_flow_lb_s"], "lb/s"),
        fuel_injection_velocity=Q_(fu["book_velocity_ft_s"], "ft/s"),
    )
    assert rm.m == pytest.approx(INJ["book_momentum_ratio_a1"], abs=0.005)


@pytest.mark.parametrize("c", STR["cases"], ids=lambda c: c["name"])
def test_liner_stress_vs_sp125_sample_calc_4_4(c: dict[str, Any]) -> None:
    dt_f = c["q_btu_in2_s"] * c["thickness_in"] / c["k_btu_in_s_F"]  # SP-125 eq. (4-19)
    s = liner_stress(
        coolant_pressure_profile=Q_(np.array([c["coolant_psia"]]), "psi"),
        gas_static_pressure_profile=Q_(np.array([c["gas_psia"]]), "psi"),
        liner_radius_profile=Q_(np.array([c["radius_in"]]), "inch"),
        liner_thickness=Q_(c["thickness_in"], "inch"),
        hot_wall_temperature_profile=Q_(np.array([1000.0 + dt_f]), "degR"),
        coolant_wall_temperature_profile=Q_(np.array([1000.0]), "degR"),
        elastic_modulus=Q_(c["E_psi"], "psi"),
        thermal_expansion=Q_(c["alpha_per_F"], "1/degR"),
        poisson_ratio=Q_(c["nu"], ""),
    ).m_as("psi")[0]
    print(f"{c['name']}: {s:.0f} psi vs SP-125 {c['book_stress_psi']} psi")
    assert s == pytest.approx(c["book_stress_psi"], rel=STR["tolerance"]["rel"])


@pytest.mark.parametrize("side", ["oxidizer", "fuel"])
def test_pressure_schedule_known_answer(side: str) -> None:
    sched = FEED["schedule_psi"]
    p = Q_(sched["injector_end_pressure"], "psi")
    for step in sched[side]["steps"]:
        p = tank_pressure(downstream_pressure=p, line_pressure_drop=Q_(step, "psi"))
    assert p.m_as("psi") == pytest.approx(sched[side]["pump_discharge"], rel=1e-12)


def test_fac_injector_end_pressure_vs_table_3_3() -> None:
    f = FEED["fac"]
    c = f["conditions"]
    pi = cr.INJECTOR_END_PRESSURE(
        fuel_temperature=Q_(c["fuel_temperature_k"], "K"),
        oxidizer_temperature=Q_(c["oxidizer_temperature_k"], "K"),
        mixture_ratio=Q_(c["mixture_ratio"], ""),
        chamber_pressure=Q_(c["nozzle_stagnation_psia"], "psi"),
        contraction_ratio=Q_(c["contraction_ratio"], ""),
        fuel=c["fuel"],
        oxidizer=c["oxidizer"],
    ).m_as("psi")
    ratio = pi / c["nozzle_stagnation_psia"]
    print(f"FAC (p_c)_i / p_ns = {ratio:.4f} vs SP-125 {f['book_ratio']:.4f}")
    assert ratio == pytest.approx(f["achieved"]["ratio"], abs=5e-4)
    assert ratio / f["book_ratio"] - 1 == pytest.approx(f["achieved"]["error"], abs=5e-4)
