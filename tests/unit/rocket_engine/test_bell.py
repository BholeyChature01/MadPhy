"""Bell designer models: scaling of the MOC contour and the SP-8120 reference cone."""

from __future__ import annotations

import math

import pytest

from madphy.core.units import Q_
from rocket_engine.nozzle.bell import (
    BELL_MODELS,
    bell_length_fraction,
    reference_cone_length,
    throat_radius,
)


def test_throat_radius_of_circle() -> None:
    assert throat_radius(Q_(math.pi, "cm^2")).m_as("cm") == pytest.approx(1.0)


def test_reference_cone_is_15_degrees_from_the_throat() -> None:
    # area ratio 4 -> exit radius 2 rt; length = rt / tan 15 deg
    length = reference_cone_length(Q_(math.pi, "cm^2"), Q_(4.0, ""))
    assert length.m_as("cm") == pytest.approx(1.0 / math.tan(math.radians(15.0)))


def test_contour_scales_with_throat_radius() -> None:
    args = {"area_ratio": Q_(4.0, ""), "throat_gamma": Q_(1.2, "")}
    small = BELL_MODELS["nozzle_length"](throat_area=Q_(math.pi, "cm^2"), **args)
    big = BELL_MODELS["nozzle_length"](throat_area=Q_(4 * math.pi, "cm^2"), **args)
    assert big.m_as("cm") == pytest.approx(2 * small.m_as("cm"))
    r = BELL_MODELS["exit_radius"](throat_area=Q_(math.pi, "cm^2"), **args)
    assert r.m_as("cm") ** 2 == pytest.approx(4.0, rel=5e-3)


def test_length_fraction() -> None:
    assert bell_length_fraction(Q_(8, "cm"), Q_(10, "cm")).m == pytest.approx(0.8)
