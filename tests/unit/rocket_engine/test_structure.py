"""Liner and jacket stresses (rib-span bending, SP-125 eq. 4-31, hoop stress) and the checks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from madphy.core.provenance import NotComputed
from madphy.core.units import Q_
from madphy.core.verification import CheckStatus, run_checks
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec
from rocket_engine.structure import jacket_hoop_stress, liner_rib_span_stress, liner_stress

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


def test_liner_stress_reproduces_sp125_sample_calc_4_4() -> None:
    # A-1 throat tube: (1500 - 562) psi x 0.427 in / 0.020 in = 20,000 psi, plus
    # E alpha q t / (2 (1 - nu) k) = 32,500 psi; q t / k = 3.00 x 0.020 / 3.19e-4 deg F.
    dt_f = 3.00 * 0.020 / 3.19e-4
    s = liner_stress(
        coolant_pressure_profile=Q_(np.array([1500.0]), "psi"),
        gas_static_pressure_profile=Q_(np.array([562.0]), "psi"),
        liner_radius_profile=Q_(np.array([0.427]), "inch"),
        liner_thickness=Q_(0.020, "inch"),
        hot_wall_temperature_profile=Q_(np.array([1188.0]), "degR"),
        coolant_wall_temperature_profile=Q_(np.array([1188.0 - dt_f]), "degR"),
        elastic_modulus=Q_(28e6, "psi"),
        thermal_expansion=Q_(8e-6, "1/degR"),
        poisson_ratio=Q_(0.35, ""),
    )
    assert s.m_as("psi")[0] == pytest.approx(20_000 + 32_500, rel=5e-3)


def test_jacket_hoop_stress_is_half_ring_equilibrium_through_a_channel() -> None:
    # Closeout carries p_g r + p_co h over t_o = 3 - 1 - 1 = 1 mm:
    # (1 MPa x 10 mm + 5 MPa x 1 mm) / 1 mm = 15 MPa; (0.1 x 20 + 4 x 1) / 1 = 6 MPa.
    s = jacket_hoop_stress(
        coolant_pressure_profile=Q_(np.array([50.0, 40.0]), "bar"),
        gas_static_pressure_profile=Q_(np.array([10.0, 1.0]), "bar"),
        cooling_wall_radius=Q_(np.array([10.0, 20.0]), "mm"),
        liner_thickness=Q_(1.0, "mm"),
        channel_height=Q_(1.0, "mm"),
        wall_thickness=Q_(3.0, "mm"),
    )
    assert s.m_as("MPa") == pytest.approx([15.0, 6.0])
    # Below SP-125's free coaxial outer shell p_co R_o / t_o (5 x 12, 4 x 22 MPa).
    assert np.all(s.m_as("MPa") < [5.0 * 12.0, 4.0 * 22.0])


def test_rib_span_stress_is_fixed_beam_bending_plus_thermal() -> None:
    # Fixed-fixed strip: M = dp w^2 / 12 at the ribs, sigma = 6 M / t^2 = dp w^2 / (2 t^2).
    # 4 MPa x (2 mm)^2 / (2 x (1 mm)^2) = 8 MPa; thermal 100 GPa x 1e-5 x 100 K / (2 x 0.75).
    s = liner_rib_span_stress(
        coolant_pressure_profile=Q_(np.array([50.0]), "bar"),
        gas_static_pressure_profile=Q_(np.array([10.0]), "bar"),
        channel_width_profile=Q_(np.array([2.0]), "mm"),
        liner_thickness=Q_(1.0, "mm"),
        hot_wall_temperature_profile=Q_(np.array([600.0]), "K"),
        coolant_wall_temperature_profile=Q_(np.array([500.0]), "K"),
        elastic_modulus=Q_(100.0, "GPa"),
        thermal_expansion=Q_(1e-5, "1/K"),
        poisson_ratio=Q_(0.25, ""),
    )
    assert s.m_as("MPa")[0] == pytest.approx(8.0 + 100e3 * 1e-5 * 100 / 1.5)


STRUCTURE = {
    "elastic_modulus": "120 GPa",
    "thermal_expansion": "17e-6 1/K",
    "poisson_ratio": 0.33,
    "yield_strength": "2000 MPa",
    "yield_strength_temperature": "1100 K",
    "safety_factor": 1.0,
}


def _design(**change: Any) -> Any:
    data = json.loads((EXAMPLES / "methalox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    data["nozzle"]["cooling"]["structure"] = {**STRUCTURE, **change}
    return PLUGIN.design(RocketEngineSpec.model_validate(data))


def _status(d: Any) -> dict[str, CheckStatus]:
    return {r.check_id.split(".")[-1]: r.status for r in run_checks(d, PLUGIN.checks()).results}


def test_structure_on_the_methalox_example() -> None:
    d = _design()
    liner = d.card["liner_stress_profile"].quantity.m_as("MPa")
    jacket = d.card["jacket_hoop_stress_profile"].quantity.m_as("MPa")
    assert liner.shape == jacket.shape == d.card["cooling_station_x"].quantity.shape
    assert np.all(liner > 0) and np.all(jacket > 0)
    assert "liner_radius_profile" not in d.card
    # the ribs carry the hoop load: rib-span bending is far below the coaxial-shell pR/t term
    c = d.card
    shell = (
        (c["coolant_pressure_profile"].quantity - c["gas_static_pressure_profile"].quantity)
        * c["cooling_wall_radius"].quantity
        / c["liner_thickness"].quantity
    )
    span = (
        (c["coolant_pressure_profile"].quantity - c["gas_static_pressure_profile"].quantity)
        * c["channel_width_profile"].quantity ** 2
        / (2 * c["liner_thickness"].quantity ** 2)
    )
    assert float(span.m_as("MPa").max()) < 0.2 * float(shell.m_as("MPa").max())
    st = _status(d)
    for k in ("liner_stress_margin", "jacket_stress_margin", "structural_allowable_temperature"):
        assert st[k] == CheckStatus.PASS


@pytest.mark.parametrize(
    ("change", "check"),
    [
        ({"yield_strength": "50 MPa"}, "liner_stress_margin"),
        ({"yield_strength": "50 MPa"}, "jacket_stress_margin"),
        ({"yield_strength_temperature": "500 K"}, "structural_allowable_temperature"),
    ],
)
def test_each_structure_check_trips(change: dict[str, Any], check: str) -> None:
    assert _status(_design(**change))[check] == CheckStatus.FAIL


def test_failing_closeout_reports_the_thickness_that_just_passes() -> None:
    d = _design(yield_strength="50 MPa")
    (r,) = [
        r
        for r in run_checks(d, PLUGIN.checks()).results
        if r.check_id.endswith("jacket_stress_margin")
    ]
    need = float(r.message.split("wall_thickness >= ")[1].split(" mm")[0])
    c = d.card
    lh = c["liner_thickness"].quantity.m_as("mm") + c["channel_height"].quantity.m_as("mm")
    data = json.loads((EXAMPLES / "methalox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    data["nozzle"]["cooling"]["structure"] = {**STRUCTURE, "yield_strength": "50 MPa"}
    for wall, ok in ((need + 0.01, CheckStatus.PASS), (lh + 0.98 * (need - lh), CheckStatus.FAIL)):
        data["nozzle"]["wall_thickness"] = f"{wall} mm"
        assert (
            _status(PLUGIN.design(RocketEngineSpec.model_validate(data)))["jacket_stress_margin"]
            == ok
        )


def test_safety_factor_scales_the_applied_stress() -> None:
    d = _design()
    peak = float(d.card["liner_stress_profile"].quantity.m_as("MPa").max())
    assert _status(_design(yield_strength=f"{1.1 * peak} MPa"))["liner_stress_margin"] == "pass"
    tight = _design(yield_strength=f"{1.1 * peak} MPa", safety_factor=1.2)
    assert _status(tight)["liner_stress_margin"] == CheckStatus.FAIL


def test_no_structure_section_is_not_computed() -> None:
    data = json.loads((EXAMPLES / "methalox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    del data["nozzle"]["cooling"]["structure"]
    d = PLUGIN.design(RocketEngineSpec.model_validate(data))
    assert isinstance(d.card["structure"], NotComputed)
    assert _status(d)["liner_stress_margin"] == CheckStatus.NOT_APPLICABLE
