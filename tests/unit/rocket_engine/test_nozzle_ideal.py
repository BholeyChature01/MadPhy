"""Ideal rocket nozzle relations (RP-1311 Part I eqs. 6.7-6.13 with NACA 1135 eqs. 43-45)."""

from __future__ import annotations

import pytest

from madphy.core.units import Q_
from rocket_engine.gasdyn.isentropic import area_ratio, pressure_ratio
from rocket_engine.gasdyn.nozzle_ideal import (
    characteristic_velocity_ideal,
    mass_flow,
    throat_area,
    thrust_coefficient_at_ambient,
    thrust_coefficient_ideal,
    thrust_coefficient_max,
)

G = Q_(1.4, "")
ONE = Q_(1.0, "")


def test_c_star_matches_rp1311_example_8() -> None:
    # Chamber gamma_s, M and T from RP-1311 Part II p. 145; published c* 2333.4 m/s. The ideal
    # (frozen-gamma) formula is within 0.1 % here because gamma barely changes to the throat.
    c = characteristic_velocity_ideal(Q_(1.1449, ""), Q_(12.723, "g/mol"), Q_(3389.27, "K"))
    assert c.m_as("m/s") == pytest.approx(2333.4, rel=1e-3)


def test_c_f_tends_to_vacuum_limit() -> None:
    values = []
    for mach in (2.0, 4.0, 8.0, 16.0, 64.0):
        m = Q_(mach, "")
        eps = area_ratio(m, G)
        values.append(thrust_coefficient_ideal(G, pressure_ratio(m, G), Q_(0.0, ""), eps).m)
    cf_max = thrust_coefficient_max(G).m
    assert values == sorted(values)
    assert all(v < cf_max for v in values)
    assert values[-1] == pytest.approx(cf_max, rel=1e-3)  # T/Tt = 1/820 at M = 64


def test_c_f_pressure_term() -> None:
    m = Q_(3.0, "")
    eps, pe = area_ratio(m, G), pressure_ratio(m, G)
    matched = thrust_coefficient_ideal(G, pe, pe, eps)  # pe = pa: momentum thrust only
    vac = thrust_coefficient_ideal(G, pe, Q_(0.0, ""), eps)
    assert vac.m - matched.m == pytest.approx(pe.m * eps.m)


def test_ambient_c_f_from_vacuum_impulse() -> None:
    # RP-1311 Part II p. 145, Example 8, eps = 50: Ivac 4487.8 m/s, Isp(pe = pa) 4309.8 m/s,
    # c* 2333.4 m/s, pe = 0.08135 bar, pc = 53.317 bar. At pa = pe this must give CF = 1.8470.
    cf = thrust_coefficient_at_ambient(
        Q_(4487.8, "m/s"), Q_(2333.4, "m/s"), Q_(50.0, ""), Q_(0.08135, "bar"), Q_(53.317, "bar")
    )
    assert cf.m == pytest.approx(1.8470, rel=5e-4)


def test_sizing_chain() -> None:
    at = throat_area(Q_(5.0, "kN"), Q_(1.5, ""), Q_(20.0, "bar"))
    assert at.m_as("m**2") == pytest.approx(5000.0 / (1.5 * 20e5))
    md = mass_flow(Q_(20.0, "bar"), at, Q_(1800.0, "m/s"))
    assert md.m_as("kg/s") == pytest.approx(20e5 * at.m_as("m**2") / 1800.0)
    assert (thrust_coefficient_max(G) * ONE).m > 1.8
