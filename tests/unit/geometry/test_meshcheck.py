"""Known-answer tests for the independent mesh checker."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from madphy.geometry.meshcheck import check_mesh, check_stl, check_stl_full, read_stl, write_stl

# Unit cube, outward-facing triangles (counter-clockwise seen from outside).
CUBE_V = np.array(
    [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]],
    dtype=float,
)
CUBE_F = np.array(
    [
        [0, 2, 1],
        [0, 3, 2],  # z = 0 (normal -z)
        [4, 5, 6],
        [4, 6, 7],  # z = 1
        [0, 1, 5],
        [0, 5, 4],  # y = 0
        [2, 3, 7],
        [2, 7, 6],  # y = 1
        [1, 2, 6],
        [1, 6, 5],  # x = 1
        [0, 4, 7],
        [0, 7, 3],  # x = 0
    ]
)


def torus(R: float, r: float, n: int, m: int) -> tuple[np.ndarray, np.ndarray]:
    u = np.linspace(0, 2 * np.pi, n, endpoint=False)
    v = np.linspace(0, 2 * np.pi, m, endpoint=False)
    uu, vv = np.meshgrid(u, v, indexing="ij")
    V = np.stack(
        [(R + r * np.cos(vv)) * np.cos(uu), (R + r * np.cos(vv)) * np.sin(uu), r * np.sin(vv)],
        axis=-1,
    ).reshape(-1, 3)
    idx = np.arange(n * m).reshape(n, m)
    a, b = idx, np.roll(idx, -1, axis=0)
    c, d = np.roll(b, -1, axis=1), np.roll(a, -1, axis=1)
    F = np.concatenate([np.stack([a, b, c], -1), np.stack([a, c, d], -1)]).reshape(-1, 3)
    return V, F


def test_unit_cube_is_closed_genus_zero_volume_one() -> None:
    r = check_mesh(CUBE_V, CUBE_F)
    assert r.watertight
    assert r.boundary_edges == 0 and r.nonmanifold_edges == 0 and r.inconsistent_edges == 0
    assert r.components == 1
    assert r.euler == 2 and r.genus == [0]
    assert r.volume == pytest.approx(1.0)
    assert r.bbox_min == pytest.approx([0, 0, 0]) and r.bbox_max == pytest.approx([1, 1, 1])


def test_open_cube_reports_boundary() -> None:
    r = check_mesh(CUBE_V, CUBE_F[2:])  # remove the z=0 face
    assert not r.watertight
    assert r.boundary_edges == 4


def test_flipped_triangle_reports_inconsistent_orientation() -> None:
    F = CUBE_F.copy()
    F[0] = F[0][::-1]
    r = check_mesh(CUBE_V, F)
    assert not r.watertight
    assert r.inconsistent_edges > 0


def test_nonmanifold_edge_detected() -> None:
    # Two cubes sharing exactly one edge, with the second cube's vertices welded onto it.
    V2 = CUBE_V + np.array([1.0, 1.0, 0.0])
    V = np.concatenate([CUBE_V, V2])
    F = np.concatenate([CUBE_F, CUBE_F + 8])
    r = check_mesh(V, F, weld=True)
    assert r.nonmanifold_edges == 1


def test_torus_genus_one_and_volume() -> None:
    R, rr, n, m = 3.0, 1.0, 128, 64
    V, F = torus(R, rr, n, m)
    r = check_mesh(V, F)
    assert r.watertight
    assert r.genus == [1]
    # Inscribed polygons lose a leading-order fraction (2 pi/k)^2 / 6 per direction.
    shrink = 1 - (2 * math.pi / m) ** 2 / 6 - (2 * math.pi / n) ** 2 / 6
    assert r.volume == pytest.approx(2 * math.pi**2 * R * rr**2 * shrink, rel=2e-4)


def test_two_components() -> None:
    V = np.concatenate([CUBE_V, CUBE_V + 5.0])
    F = np.concatenate([CUBE_F, CUBE_F + 8])
    r = check_mesh(V, F)
    assert r.components == 2
    assert r.volume == pytest.approx(2.0)
    assert r.component_volumes == pytest.approx([1.0, 1.0])


def test_internal_cavity_has_negative_component_volume() -> None:
    # 3x3x3 cube with an inward-facing unit cube inside: solid volume 26, cavity -1.
    outer = CUBE_V * 3.0
    inner = CUBE_V + 1.0
    V = np.concatenate([outer, inner])
    F = np.concatenate([CUBE_F, CUBE_F[:, ::-1] + 8])
    r = check_mesh(V, F)
    assert r.watertight and r.components == 2
    assert r.volume == pytest.approx(26.0)
    assert r.component_volumes == pytest.approx([27.0, -1.0])
    assert sorted(r.genus) == [0, 0]


@pytest.mark.parametrize("binary", [True, False])
def test_stl_round_trip(tmp_path: Path, binary: bool) -> None:
    p = tmp_path / "cube.stl"
    write_stl(p, CUBE_V, CUBE_F, binary=binary)
    V, F = read_stl(p)
    assert len(V) == 8 and len(F) == 12  # vertices welded back together
    r = check_stl(p)
    assert r.watertight and r.volume == pytest.approx(1.0)


def test_degenerate_triangles_reported_and_droppable(tmp_path: Path) -> None:
    # Add a zero-area sliver on an existing edge: it breaks manifoldness until dropped.
    F = np.concatenate([CUBE_F, [[0, 1, 1]]])
    raw = check_mesh(CUBE_V, F)
    assert raw.degenerate_triangles == 1 and not raw.watertight
    clean = check_mesh(CUBE_V, F, drop_degenerate=True)
    assert clean.watertight and clean.volume == pytest.approx(1.0)
    p = tmp_path / "sliver.stl"
    write_stl(p, CUBE_V, F)
    full = check_stl_full(p)
    assert full["raw"]["degenerate_triangles"] == 1
    assert full["degenerates_dropped"]["watertight"] is True
