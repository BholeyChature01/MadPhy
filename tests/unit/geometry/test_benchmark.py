"""Tests for the shared benchmark geometry (test geometry, not a design)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from madphy.geometry.benchmark import (
    band_volume,
    channel_volume,
    load_case,
    reference_volume,
    tables,
)

CASE = load_case()
C = CASE.contour


def test_contour_end_and_throat_radii() -> None:
    x = np.linspace(C.x_min, C.x_max, 20001)
    r = C.r(x)
    assert C.r(np.array([C.x_min]))[0] == pytest.approx(CASE.p["contour"]["chamber_radius"])
    assert C.r(np.array([C.x_max]))[0] == pytest.approx(CASE.p["contour"]["exit_radius"])
    assert C.r(np.array([0.0]))[0] == pytest.approx(CASE.p["contour"]["throat_radius"])
    assert r.min() == pytest.approx(CASE.p["contour"]["throat_radius"], abs=1e-6)  # grid


def test_contour_is_c1_continuous_at_breakpoints() -> None:
    eps = 1e-6
    for xb in C.breakpoints[1:-1]:
        left, right = C.r(np.array([xb - eps])), C.r(np.array([xb + eps]))
        assert left[0] == pytest.approx(right[0], abs=1e-5), xb
        sl = (C.r(np.array([xb - eps])) - C.r(np.array([xb - 2 * eps]))) / eps
        sr = (C.r(np.array([xb + 2 * eps])) - C.r(np.array([xb + eps]))) / eps
        assert sl[0] == pytest.approx(sr[0], abs=1e-3), xb


def test_phi_at_throat_matches_formula() -> None:
    t = tables(CASE, "A", n=4001)
    i = int(np.argmin(np.abs(t["x"])))
    ch, ly = CASE.p["channels"], CASE.p["layers"]
    r_mid = CASE.p["contour"]["throat_radius"] + ly["liner_thickness"] + ly["channel_height"] / 2
    expected = 2 * math.pi / ch["count"] - ch["land_width"] / r_mid
    assert t["phi"][i] == pytest.approx(expected, rel=1e-6)
    assert np.all(t["phi"] > 0)


def test_layers_are_stacked() -> None:
    t = tables(CASE, "A", n=2001)
    assert np.all(t["r1"] > t["r_w"]) and np.all(t["r2"] > t["r1"]) and np.all(t["r_out"] > t["r2"])


def test_helix_angle_monotone_and_axial_zero() -> None:
    a = tables(CASE, "A", n=2001)
    b = tables(CASE, "B", n=2001)
    assert np.all(a["theta_c"] == 0.0)
    assert np.all(np.diff(b["theta_c"]) > 0)


def test_band_and_channel_volume_known_answers() -> None:
    x = np.linspace(0.0, 10.0, 11)
    r1, r2 = np.full_like(x, 2.0), np.full_like(x, 3.0)
    assert band_volume(x, r1, r2) == pytest.approx(math.pi * (9 - 4) * 10)
    phi = np.full_like(x, 0.5)
    assert channel_volume(x, r1, r2, phi, count=4) == pytest.approx(4 * 0.5 / 2 * (9 - 4) * 10)


def test_reference_volume_same_for_both_variants_and_plausible() -> None:
    va, vb = reference_volume(CASE, "A"), reference_volume(CASE, "B")
    assert va == pytest.approx(vb)
    t = tables(CASE, "A", n=20001)
    outer = band_volume(t["x"], t["r_w"], t["r_out"])
    assert 0.5 * outer < va < outer
