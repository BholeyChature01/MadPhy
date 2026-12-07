"""Chamber sizing from L*, contraction ratio and convergent angle: closed-form known answers."""

from __future__ import annotations

import math

import pytest

from madphy.core.units import Q_
from rocket_engine.nozzle.chamber import (
    chamber_radius,
    chamber_volume,
    convergent_length,
    cylinder_length,
    engine_length,
)


def test_chamber_volume_is_l_star_times_throat_area() -> None:
    assert chamber_volume(Q_(1.0, "m"), Q_(10.0, "cm^2")).m_as("cm^3") == pytest.approx(1000.0)


def test_chamber_radius_from_contraction_ratio() -> None:
    assert chamber_radius(Q_(1.0, "cm"), Q_(4.0, "")).m_as("cm") == pytest.approx(2.0)


def test_convergent_length_45_degrees() -> None:
    length = convergent_length(Q_(2.0, "cm"), Q_(1.0, "cm"), Q_(45.0, "degree"))
    assert length.m_as("cm") == pytest.approx(1.0)


def test_cylinder_length_closes_the_volume() -> None:
    rc, rt, lconv = Q_(2.0, "cm"), Q_(1.0, "cm"), Q_(1.0, "cm")
    frustum = math.pi * 1.0 * (4.0 + 2.0 + 1.0) / 3.0  # cm^3
    vc = Q_(frustum + math.pi * 4.0 * 5.0, "cm^3")  # plus a 5 cm cylinder of radius 2
    assert cylinder_length(vc, rc, rt, lconv).m_as("cm") == pytest.approx(5.0)
    # cone alone larger than V_c: negative, reported by the chamber_cylinder_positive check
    assert cylinder_length(Q_(frustum / 2, "cm^3"), rc, rt, lconv).m < 0


def test_engine_length_is_the_sum() -> None:
    total = engine_length(Q_(5.0, "cm"), Q_(1.0, "cm"), Q_(10.0, "cm"))
    assert total.m_as("cm") == pytest.approx(16.0)
