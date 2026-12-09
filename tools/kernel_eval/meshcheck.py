"""Independent triangle-mesh checker (numpy + scipy.sparse), so no kernel grades its own output.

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
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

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
    """Merge bit-identical float32 vertex coordinates. Input shape is (m, 3, 3).

    Sorts the raw bits (lexsort) instead of np.unique(axis=0), which uses several times the
    memory on tens of millions of rows. Adding 0.0 folds -0.0 into 0.0 so the two weld.
    """
    flat = np.ascontiguousarray(tri_vertices, dtype=np.float32).reshape(-1, 3) + np.float32(0.0)
    bits = flat.view(np.uint32)
    xy = (bits[:, 0].astype(np.uint64) << np.uint64(32)) | bits[:, 1]
    z = bits[:, 2]
    order = np.lexsort((z, xy))
    xy, z = xy[order], z[order]
    first = np.empty(len(order), dtype=bool)
    first[0] = True
    first[1:] = (xy[1:] != xy[:-1]) | (z[1:] != z[:-1])
    del xy, z
    inverse = np.empty(len(order), dtype=np.int32)
    inverse[order] = np.cumsum(first, dtype=np.int64) - 1
    V = flat[order[first]].astype(np.float64)
    return V, inverse.reshape(-1, 3)


def read_stl(path: str | Path) -> tuple[np.ndarray, np.ndarray]:
    """Read a binary or ASCII STL and return welded ``(vertices, faces)``."""
    path = Path(path)
    size = path.stat().st_size
    with path.open("rb") as f:
        head = f.read(84)
    if size >= 84:
        (n,) = struct.unpack_from("<I", head, 80)
        if 84 + 50 * n == size:
            rec = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")], align=False)
            # memmap: pages are read on demand instead of holding the whole file in RAM
            tris = np.memmap(path, dtype=rec, mode="r", offset=84, shape=(n,))["v"]
            return _weld(tris)
    text = path.read_text(encoding="ascii", errors="replace")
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


def _tri_stats(V: np.ndarray, F: np.ndarray, chunk: int = 1 << 20) -> tuple[np.ndarray, np.ndarray]:
    """Per-triangle (degenerate flag, signed volume), chunked so V[F] is never built whole."""
    degenerate = np.empty(len(F), dtype=bool)
    signed = np.empty(len(F), dtype=np.float64)
    for i in range(0, len(F), chunk):
        f = F[i : i + chunk]
        t = V[f]
        cross = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        degenerate[i : i + chunk] = (
            (f[:, 0] == f[:, 1])
            | (f[:, 1] == f[:, 2])
            | (f[:, 0] == f[:, 2])
            | ~np.any(cross, axis=1)
        )
        signed[i : i + chunk] = np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])) / 6.0
    return degenerate, signed


def check_mesh(
    V: np.ndarray, F: np.ndarray, *, weld: bool = False, drop_degenerate: bool = False
) -> MeshReport:
    V = np.asarray(V, dtype=np.float64)
    F = np.asarray(F)
    if weld:
        V, F = _weld(V[F])
    degenerate_mask, signed = _tri_stats(V, F)
    if drop_degenerate:
        F, signed = F[~degenerate_mask], signed[~degenerate_mask]
        degenerate_mask = degenerate_mask[~degenerate_mask]
    n = len(V)

    # Edges as single int64 keys a*n + b; 1-D sorts are far lighter than unique(axis=0) on rows.
    a = F.ravel().astype(np.int64)
    b = F[:, [1, 2, 0]].ravel().astype(np.int64)
    _, dir_counts = np.unique(a * n + b, return_counts=True)
    und, und_counts = np.unique(np.minimum(a, b) * n + np.maximum(a, b), return_counts=True)
    del a, b
    eu, ev = und // n, und % n
    del und

    graph = coo_matrix((np.ones(len(eu), dtype=np.int8), (eu, ev)), shape=(n, n))
    _, labels = connected_components(graph, directed=False)
    del graph
    used = np.unique(F)
    comp_ids, comp_of_vertex = np.unique(labels[used], return_inverse=True)
    k = len(comp_ids)
    face_comp = np.searchsorted(comp_ids, labels[F[:, 0]])
    chi = (
        np.bincount(comp_of_vertex, minlength=k)
        - np.bincount(np.searchsorted(comp_ids, labels[eu]), minlength=k)
        + np.bincount(face_comp, minlength=k)
    )
    genus: list[int | None] = [int((2 - c) // 2) if c % 2 == 0 else None for c in chi]
    comp_vols = np.bincount(face_comp, weights=signed, minlength=k)
    return MeshReport(
        n_vertices=len(used),
        n_triangles=len(F),
        n_edges=len(eu),
        boundary_edges=int(np.count_nonzero(und_counts == 1)),
        nonmanifold_edges=int(np.count_nonzero(und_counts > 2)),
        inconsistent_edges=int(np.count_nonzero(dir_counts > 1)),
        degenerate_triangles=int(np.count_nonzero(degenerate_mask)),
        components=k,
        euler=len(used) - len(eu) + len(F),
        genus=genus,
        volume=float(signed.sum()),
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
