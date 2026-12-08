"""Known answers and scaling laws for the cooling correlations (SI floats)."""

from __future__ import annotations

import math

import pytest

from rocket_engine.cooling import correlations as k

BARTZ = {
    "throat_diameter": 0.05,
    "curvature_ratio": 1.5,
    "viscosity": 1.0e-4,
    "cp": 2000.0,
    "prandtl": 0.6,
    "chamber_pressure": 2.0e6,
    "c_star": 1800.0,
    "area_ratio": 1.0,
    "sigma": 1.0,
}


def test_bartz_matches_sp125_eq_4_13_by_hand() -> None:
    b = BARTZ
    by_hand = (
        0.026 / b["throat_diameter"] ** 0.2
        * b["viscosity"] ** 0.2 * b["cp"] / b["prandtl"] ** 0.6
        * (b["chamber_pressure"] / b["c_star"]) ** 0.8
        * (1.0 / b["curvature_ratio"] * 2.0) ** 0.1  # D_t / R with R = ratio * r_t
    )  # fmt: skip
    assert k.bartz(**b) == pytest.approx(by_hand, rel=1e-12)


def test_bartz_scaling_laws() -> None:
    h = k.bartz(**BARTZ)
    assert k.bartz(**{**BARTZ, "chamber_pressure": 4.0e6}) == pytest.approx(h * 2**0.8)
    # R scales with r_t, so only D_t^-0.2 remains.
    assert k.bartz(**{**BARTZ, "throat_diameter": 0.1}) == pytest.approx(h * 2**-0.2)
    assert k.bartz(**{**BARTZ, "area_ratio": 4.0}) == pytest.approx(h * 4**-0.9)


def test_bartz_sigma_is_one_for_cold_free_stream_at_rest() -> None:
    assert k.bartz_sigma(wall_to_stagnation=1.0, mach=0.0, gamma=1.2) == pytest.approx(1.0)
    # Cold wall raises sigma above 1 (SP-125 Fig. 4-24 trend).
    assert k.bartz_sigma(wall_to_stagnation=0.3, mach=1.0, gamma=1.2) > 1.0


def test_adiabatic_wall_temperature() -> None:
    assert k.adiabatic_wall_temperature(3500.0, 0.0, 1.2, 0.9) == pytest.approx(3500.0)
    assert k.adiabatic_wall_temperature(3500.0, 2.0, 1.2, 1.0) == pytest.approx(3500.0)
    ts = 3500.0 / (1 + 0.1 * 4.0)
    assert k.adiabatic_wall_temperature(3500.0, 2.0, 1.2, 0.9) == pytest.approx(
        ts + 0.9 * (3500.0 - ts)
    )


def test_gnielinski_hand_value_and_dittus_boelter_overlap() -> None:
    # Re 1e5, Pr 0.7: f = (0.790 ln 1e5 - 1.64)^-2 = 0.017992 (Petukhov, smooth);
    # Nu = (f/8)(Re - 1000) Pr / (1 + 12.7 sqrt(f/8)(Pr^(2/3) - 1)) = 178.6 (hand calculation).
    assert k.petukhov_smooth_friction(1.0e5) == pytest.approx(0.017992, rel=1e-4)
    nu = k.gnielinski(1.0e5, 0.7)
    assert nu == pytest.approx(178.6, rel=1e-3)
    # Where both correlations hold, they agree within their stated scatter (Dittus-Boelter 199).
    assert nu == pytest.approx(0.023 * 1e5**0.8 * 0.7**0.4, rel=0.15)


def test_gnielinski_refuses_laminar_reynolds() -> None:
    with pytest.raises(ValueError, match="laminar"):
        k.gnielinski(1000.0, 5.0)


def test_colebrook_satisfies_its_equation_and_rough_limit() -> None:
    for re, rr in ((1e4, 0.0), (1e5, 1e-3), (1e6, 1e-2)):
        f = k.colebrook(re, rr)
        rhs = -2.0 * math.log10(rr / 3.7 + 2.51 / (re * math.sqrt(f)))
        assert 1 / math.sqrt(f) == pytest.approx(rhs, rel=1e-10)
    # Fully rough limit (Re -> infinity): 1/sqrt(f) = -2 log10(rr/3.7).
    assert k.colebrook(1e12, 1e-2) == pytest.approx((-2 * math.log10(1e-2 / 3.7)) ** -2, rel=1e-4)


def test_darcy_friction_is_laminar_below_transition() -> None:
    assert k.darcy_friction(1000.0, 1e-3) == pytest.approx(64 / 1000.0)
    assert k.darcy_friction(1e5, 1e-3) == pytest.approx(k.colebrook(1e5, 1e-3))


def test_fin_efficiency() -> None:
    assert k.fin_efficiency(1e-9) == pytest.approx(1.0)
    assert k.fin_efficiency(1.0) == pytest.approx(math.tanh(1.0))
    assert k.fin_efficiency(10.0) == pytest.approx(0.1, rel=1e-6)


def test_taylor_known_answer_by_hand() -> None:
    """NASA TM X-52437 eq. (1) at Re 1e5, Pr 0.7, T_w/T_b 2, x/D 10, by hand:
    exponent -(0.57 - 1.59/10) = -0.411; 1e5^0.8 = 1e4; 0.7^0.4 = 0.867040; 2^-0.411 = 0.752095;
    Nu = 0.023 * 1e4 * 0.867040 * 0.752095 = 149.98."""
    assert k.taylor(1.0e5, 0.7, 2.0, 10.0) == pytest.approx(149.98, rel=1e-4)


def test_taylor_reduces_to_constant_property_form() -> None:
    # T_w/T_b = 1: the property-ratio factor is 1 at any x/D (Dittus-Boelter form, eq. (1)).
    assert k.taylor(2.0e5, 1.2, 1.0, 50.0) == pytest.approx(k.dittus_boelter(2.0e5, 1.2))


def test_taylor_range_is_table_i() -> None:
    assert k.TAYLOR_RANGE == {
        "reynolds": (7.5e3, 1.38e7),
        "wall_to_bulk": (1.1, 27.6),
        "x_over_d": (2.0, 252.0),
    }
    assert k.taylor_in_range(1.0e5, 2.0, 10.0)
    assert not k.taylor_in_range(1.0e5, 1.05, 10.0)
    assert not k.taylor_in_range(1.0e5, 2.0, 300.0)
