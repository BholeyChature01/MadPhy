"""RevolvedPart: validation and the exact reference volume."""

from __future__ import annotations

import math

import numpy as np
import pytest

from madphy.core.errors import GeometryError
from madphy.geometry.parts import RevolvedPart, parts_job


def _a(*v: float) -> np.ndarray:
    return np.array(v, dtype=np.float64)


def test_tube_volume() -> None:
    p = RevolvedPart("tube", _a(0, 10), _a(1, 1), _a(2, 2))
    assert p.volume() == pytest.approx(math.pi * 3 * 10)


def test_cone_volume_is_exact_for_a_linear_profile() -> None:
    # solid cone, radius 3 -> 0 over height 6: pi r^2 h / 3, closing to a point at the tip
    p = RevolvedPart("cone", _a(0, 2, 6), _a(0, 0, 0), _a(3, 2, 0))
    assert p.volume() == pytest.approx(math.pi * 9 * 6 / 3)


@pytest.mark.parametrize(
    ("x", "ri", "ro"),
    [
        (_a(0, 0), _a(0, 0), _a(1, 1)),  # x not increasing
        (_a(0, 1), _a(-1, 0), _a(1, 1)),  # negative radius
        (_a(0, 1, 2), _a(0, 1, 0), _a(1, 1, 1)),  # closed in the middle
        (_a(0, 1), _a(2, 2), _a(1, 1)),  # inside out
        (_a(0, 1), _a(0, np.nan), _a(1, 1)),
        (_a(0), _a(0), _a(1)),
    ],
)
def test_invalid_profiles_rejected(x: np.ndarray, ri: np.ndarray, ro: np.ndarray) -> None:
    with pytest.raises(GeometryError):
        RevolvedPart("bad", x, ri, ro)


def test_job_round_trip() -> None:
    p = RevolvedPart("tube", _a(0, 10), _a(1, 1), _a(2, 2))
    job = parts_job([p], stl_tolerance_mm=0.01)
    back = RevolvedPart.from_json(job["parts"][0])
    assert back.volume() == p.volume() and job["mode"] == "parts"
    with pytest.raises(GeometryError):
        parts_job([], stl_tolerance_mm=0.01)
