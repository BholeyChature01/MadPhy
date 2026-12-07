"""Independent triangle-mesh checker (numpy only), so no kernel grades its own output.

A mesh counts as watertight when all three hold:

* every undirected edge is used by exactly two triangles (no boundary, no non-manifold edges);
* the two uses run in opposite directions (consistent orientation);
* there are no degenerate triangles.

The genus of each closed component comes from its Euler characteristic, chi = V - E + F = 2 - 2g.
Volume uses the divergence theorem: the sum of v0 . (v1 x v2) / 6.
"""

from __future__ import annotations

import struct
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

__all__ = ["MeshReport", "check_mesh", "check_stl", "check_stl_full", "read_stl", "write_stl"]


@dataclass(frozen=True)
class MeshReport:
    n_vertices: int
    n_triangles: int
    n_edges: int
    boundary_edges: int
    nonmanifold_edges: int
    inconsistent_edges: int
    degenerate_triangles: int
    components: int
    euler: int
    genus: list[int | None] = field(default_factory=list)
    volume: float = 0.0
    component_volumes: list[float] = field(default_factory=list)
    bbox_min: list[float] = field(default_factory=list)
    bbox_max: list[float] = field(default_factory=list)

    @property
    def watertight(self) -> bool:
        return (
            self.boundary_edges == 0
            and self.nonmanifold_edges == 0
            and self.inconsistent_edges == 0
            and self.degenerate_triangles == 0
        )

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["watertight"] = self.watertight
        return d


# --- STL I/O ---------------------------------------------------------------------------------


def _weld(tri_vertices: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Merge bit-identical vertex coordinates. Input shape is (m, 3, 3)."""
    flat = np.ascontiguousarray(tri_vertices.reshape(-1, 3))
    V, inverse = np.unique(flat, axis=0, return_inverse=True)
    return V.astype(np.float64), inverse.reshape(-1, 3).astype(np.int64)


def read_stl(path: str | Path) -> tuple[np.ndarray, np.ndarray]:
    """Read a binary or ASCII STL and return welded ``(vertices, faces)``."""
    data = Path(path).read_bytes()
    if len(data) >= 84:
        (n,) = struct.unpack_from("<I", data, 80)
        if 84 + 50 * n == len(data):
            rec = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")], align=False)
            tris = np.frombuffer(data, dtype=rec, count=n, offset=84)["v"]
            return _weld(tris)
    text = data.decode("ascii", errors="replace")
    coords = [
        [float(t) for t in line.split()[1:4]]
        for line in text.splitlines()
        if line.strip().startswith("vertex")
    ]
    tris = np.asarray(coords, dtype=np.float32).reshape(-1, 3, 3)
    return _weld(tris)


def write_stl(path: str | Path, V: np.ndarray, F: np.ndarray, *, binary: bool = True) -> None:
    tri = V[F]
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    lens = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, lens, out=np.zeros_like(normals), where=lens > 0)
    if binary:
        rec = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")], align=False)
        arr = np.zeros(len(F), dtype=rec)
        arr["n"], arr["v"] = normals, tri
        Path(path).write_bytes(b"\0" * 80 + struct.pack("<I", len(F)) + arr.tobytes())
        return
    lines = ["solid mesh"]
    for n, t in zip(normals, tri, strict=True):
        lines += [f"facet normal {n[0]:e} {n[1]:e} {n[2]:e}", "outer loop"]
        lines += [f"vertex {p[0]:e} {p[1]:e} {p[2]:e}" for p in t.astype(np.float32)]
        lines += ["endloop", "endfacet"]
    lines.append("endsolid mesh")
    Path(path).write_text("\n".join(lines) + "\n", encoding="ascii")


# --- checks ----------------------------------------------------------------------------------


def _components(n_vertices: int, edges: np.ndarray) -> np.ndarray:
    """Connected-component label per vertex (label propagation with pointer jumping)."""
    labels = np.arange(n_vertices, dtype=np.int64)
    u, v = edges[:, 0], edges[:, 1]
    while True:
        m = np.minimum(labels[u], labels[v])
        new = labels.copy()
        np.minimum.at(new, u, m)
        np.minimum.at(new, v, m)
        while True:  # pointer jumping
            jumped = new[new]
            if np.array_equal(jumped, new):
                break
            new = jumped
        if np.array_equal(new, labels):
            return labels
        labels = new


def _degenerate_mask(V: np.ndarray, F: np.ndarray) -> np.ndarray:
    idx = (F[:, 0] == F[:, 1]) | (F[:, 1] == F[:, 2]) | (F[:, 0] == F[:, 2])
    tri = V[F]
    area2 = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    return idx | (area2 == 0.0)


def check_mesh(
    V: np.ndarray, F: np.ndarray, *, weld: bool = False, drop_degenerate: bool = False
) -> MeshReport:
    V = np.asarray(V, dtype=np.float64)
    F = np.asarray(F, dtype=np.int64)
    if weld:
        V, F = _weld(V[F])
    if drop_degenerate:
        F = F[~_degenerate_mask(V, F)]
    tri = V[F]
    degenerate = int(np.count_nonzero(_degenerate_mask(V, F)))

    directed = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    undirected = np.sort(directed, axis=1)
    und_unique, und_counts = np.unique(undirected, axis=0, return_counts=True)
    _, dir_counts = np.unique(directed, axis=0, return_counts=True)

    used = np.unique(F)
    labels = _components(len(V), und_unique)
    comp_of_vertex = labels[used]
    comp_ids = np.unique(comp_of_vertex)
    edge_comp = labels[und_unique[:, 0]]
    face_comp = labels[F[:, 0]]
    genus: list[int | None] = []
    for c in comp_ids:
        chi = (
            int(np.count_nonzero(comp_of_vertex == c))
            - int(np.count_nonzero(edge_comp == c))
            + int(np.count_nonzero(face_comp == c))
        )
        genus.append((2 - chi) // 2 if chi % 2 == 0 else None)

    signed = np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])) / 6.0
    volume = float(signed.sum())
    comp_index = np.searchsorted(comp_ids, face_comp)
    comp_vols = np.bincount(comp_index, weights=signed, minlength=len(comp_ids))
    return MeshReport(
        n_vertices=len(used),
        n_triangles=len(F),
        n_edges=len(und_unique),
        boundary_edges=int(np.count_nonzero(und_counts == 1)),
        nonmanifold_edges=int(np.count_nonzero(und_counts > 2)),
        inconsistent_edges=int(np.count_nonzero(dir_counts > 1)),
        degenerate_triangles=degenerate,
        components=len(comp_ids),
        euler=len(used) - len(und_unique) + len(F),
        genus=genus,
        volume=volume,
        component_volumes=sorted(comp_vols.tolist(), key=abs, reverse=True),
        bbox_min=V[used].min(axis=0).tolist(),
        bbox_max=V[used].max(axis=0).tolist(),
    )


def check_stl(path: str | Path) -> MeshReport:
    V, F = read_stl(path)
    return check_mesh(V, F)


def check_stl_full(path: str | Path) -> dict[str, Any]:
    """Raw report, plus a second report with zero-area triangles dropped if there are any.

    Zero-area triangles add no surface, but they break edge manifoldness and orientation
    counts. Reporting both shows whether they are the only defect.
    """
    V, F = read_stl(path)
    raw = check_mesh(V, F)
    out: dict[str, Any] = {"raw": raw.as_dict(), "degenerates_dropped": None}
    if raw.degenerate_triangles:
        out["degenerates_dropped"] = check_mesh(V, F, drop_degenerate=True).as_dict()
    return out
