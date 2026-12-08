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


def test_channel_array_volume_by_hand() -> None:
    from madphy.geometry.parts import ChannelArray

    # 4 channels, r 10..12 over 5 mm, rib 1 mm at r_in: phi = pi/2 - 0.1 rad per channel,
    # volume = N phi/2 (12^2 - 10^2) L = 4 (pi/2 - 0.1)/2 * 44 * 5.
    c = ChannelArray("ch", _a(0, 5), _a(10, 10), _a(12, 12), count=4, rib_width=1.0)
    assert c.volume() == pytest.approx(4 * (math.pi / 2 - 0.1) / 2 * 44 * 5)
    assert c.phi() == pytest.approx([math.pi / 2 - 0.1] * 2)


def test_channel_array_volume_on_a_cone_matches_fine_quadrature() -> None:
    from madphy.geometry.parts import ChannelArray

    c = ChannelArray("ch", _a(0, 10), _a(10, 5), _a(12, 7), count=6, rib_width=0.5)
    x = np.linspace(0, 10, 200001)
    ri, ro = 10 - 0.5 * x, 12 - 0.5 * x
    area = 6 * 0.5 * (2 * math.pi / 6 - 0.5 / ri) * (ro**2 - ri**2)
    assert c.volume() == pytest.approx(np.trapezoid(area, x), rel=1e-8)


@pytest.mark.parametrize(
    "kw",
    [
        {"count": 0, "rib_width": 1.0},
        {"count": 4, "rib_width": -1.0},
        {"count": 4, "rib_width": 20.0},  # rib wider than the pitch: no channel left
    ],
)
def test_invalid_channel_arrays_rejected(kw: dict[str, float]) -> None:
    from madphy.geometry.parts import ChannelArray

    with pytest.raises(GeometryError):
        ChannelArray("bad", _a(0, 5), _a(10, 10), _a(12, 12), **kw)  # type: ignore[arg-type]
    with pytest.raises(GeometryError):
        ChannelArray("bad", _a(0, 5), _a(0, 0), _a(12, 12), count=4, rib_width=0.0)


def test_hole_volume_and_validation() -> None:
    from madphy.geometry.parts import Hole

    h = Hole("h", (0.0, 0.0, 0.0), (3.0, 4.0, 0.0), diameter=2.0)
    assert h.volume() == pytest.approx(math.pi * 5)
    for bad in (
        {"diameter": 0.0, "end": (1.0, 0.0, 0.0)},
        {"diameter": 1.0, "end": (0.0, 0.0, 0.0)},
    ):
        with pytest.raises(GeometryError):
            Hole("bad", (0.0, 0.0, 0.0), **bad)  # type: ignore[arg-type]


def test_solids_job_round_trip_with_cuts() -> None:
    from madphy.geometry.parts import ChannelArray, Hole, Solids, cut_from_json

    body = RevolvedPart("tube", _a(0, 20), _a(5, 5), _a(10, 10))
    ring = RevolvedPart("ring", _a(2, 4), _a(6, 6), _a(8, 8))
    ch = ChannelArray("ch", _a(3, 17), _a(6, 6), _a(7, 7), count=6, rib_width=1.0)
    hole = Hole("port", (3.0, 0.0, 7.0), (3.0, 0.0, 11.0), diameter=1.0)
    s = Solids([body], [ring, ch, hole], expected_components=1)
    job = parts_job(s, stl_tolerance_mm=0.01)
    assert job["expected_components"] == 1 and [c["kind"] for c in job["cuts"]] == [
        "revolved",
        "channels",
        "hole",
    ]
    back = [cut_from_json(c) for c in job["cuts"]]
    assert [type(c) for c in back] == [RevolvedPart, ChannelArray, Hole]
    assert [c.volume() for c in back] == pytest.approx([c.volume() for c in s.cuts])
    # a plain list still works and expects one component per part
    assert parts_job([body], stl_tolerance_mm=0.01)["expected_components"] == 1


def test_reference_volume_does_not_subtract_channel_and_ring_overlap_twice() -> None:
    from madphy.geometry.parts import ChannelArray, Solids

    body = RevolvedPart("tube", _a(0, 20), _a(5, 5), _a(10, 10))
    ring = RevolvedPart("ring", _a(2, 4), _a(6, 6), _a(8, 8))  # covers the channel band
    ch = ChannelArray("ch", _a(3, 17), _a(6, 6), _a(7, 7), count=6, rib_width=1.0)
    s = Solids([body], [ring, ch])
    overlap = ch.volume() / 14.0  # channels inside the ring for 1 of their 14 mm
    assert s.reference_volume() == pytest.approx(
        body.volume() - ring.volume() - ch.volume() + overlap, rel=1e-6
    )


def test_smallest_feature_names_the_thinnest_wall_channel_or_hole() -> None:
    from madphy.geometry.parts import ChannelArray, Hole, Solids

    body = RevolvedPart("tube", _a(0, 20), _a(5, 5), _a(10, 10))
    ch = ChannelArray("ch", _a(3, 17), _a(6, 6), _a(6.4, 6.4), count=6, rib_width=1.0)
    s = Solids([body], [ch, Hole("pin", (1.0, 0.0, 9.0), (1.0, 0.0, 11.0), 0.3)])
    assert s.smallest_feature() == ("pin diameter", pytest.approx(0.3))
    assert Solids([body], [ch]).smallest_feature() == ("ch height", pytest.approx(0.4))
