"""SU2 native mesh and config files, and SU2's CSV outputs (Phase 7, domain-agnostic).

Formats from the SU2 documentation (su2code.github.io, "Mesh File"; ``config_template.cfg``
of SU2 v8.6.0): ``NDIME``, ``NELEM`` with VTK element types (9 quadrilateral, 3 line), zero-based
node indices, ``NPOIN``, ``NMARK`` / ``MARKER_TAG`` / ``MARKER_ELEMS``; config lines ``KEY= value``
with ``%`` comments. SU2 is run by the user; MadPhy only writes and reads plain text.
"""

from __future__ import annotations

import csv
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from madphy.core.errors import MadPhyError

__all__ = ["Su2Mesh", "axis_wall_mesh", "read_csv_columns", "write_config", "write_mesh"]

FArr = NDArray[np.float64]
IArr = NDArray[np.int64]

_QUAD, _LINE = 9, 3


@dataclass(frozen=True)
class Su2Mesh:
    """2-D mesh: node coordinates, counter-clockwise quads, boundary edges by marker tag."""

    points: FArr
    quads: IArr
    markers: dict[str, IArr]


def axis_wall_mesh(x: FArr, r_wall: FArr, *, n_radial: int) -> Su2Mesh:
    """Structured quads between the axis (y = 0) and a wall y = r_wall(x).

    Station i sits at x[i]; its nodes run straight from the axis to the wall in ``n_radial``
    equal steps. Markers: ``inlet`` (first station), ``outlet`` (last), ``wall``, ``axis``.
    """
    x, r_wall = np.asarray(x, dtype=np.float64), np.asarray(r_wall, dtype=np.float64)
    if n_radial < 1:
        raise MadPhyError(f"n_radial must be >= 1, got {n_radial}")
    if x.ndim != 1 or x.shape != r_wall.shape or len(x) < 2 or np.any(np.diff(x) <= 0):
        raise MadPhyError("wall stations must be strictly increasing in x (two or more)")
    if np.any(r_wall <= 0):
        raise MadPhyError("wall radius must be > 0 at every station")
    ni, nj = len(x), n_radial + 1
    frac = np.arange(nj) / n_radial
    points = np.column_stack(
        [np.repeat(x, nj), (r_wall[:, None] * frac[None, :]).ravel()]
    )  # node (i, j) is i * nj + j

    def node(i: IArr | int, j: IArr | int) -> IArr:
        return np.asarray(i, dtype=np.int64) * nj + np.asarray(j, dtype=np.int64)

    ii, jj = np.meshgrid(np.arange(ni - 1), np.arange(nj - 1), indexing="ij")
    i, j = ii.ravel(), jj.ravel()
    quads = np.column_stack([node(i, j), node(i + 1, j), node(i + 1, j + 1), node(i, j + 1)])
    along, across = np.arange(ni - 1), np.arange(nj - 1)
    markers = {
        "inlet": np.column_stack([node(0, across + 1), node(0, across)]),
        "outlet": np.column_stack([node(ni - 1, across), node(ni - 1, across + 1)]),
        "wall": np.column_stack([node(along + 1, nj - 1), node(along, nj - 1)]),
        "axis": np.column_stack([node(along, 0), node(along + 1, 0)]),
    }
    return Su2Mesh(points, quads, markers)


def write_mesh(mesh: Su2Mesh, path: Path) -> None:
    """Write ``mesh`` in SU2 native ASCII format."""
    out = ["NDIME= 2", f"NELEM= {len(mesh.quads)}"]
    out += [f"{_QUAD} {a} {b} {c} {d} {k}" for k, (a, b, c, d) in enumerate(mesh.quads)]
    out.append(f"NPOIN= {len(mesh.points)}")
    out += [f"{px:.12e} {py:.12e} {k}" for k, (px, py) in enumerate(mesh.points)]
    out.append(f"NMARK= {len(mesh.markers)}")
    for tag, edges in mesh.markers.items():
        out += [f"MARKER_TAG= {tag}", f"MARKER_ELEMS= {len(edges)}"]
        out += [f"{_LINE} {a} {b}" for a, b in edges]
    path.write_text("\n".join(out) + "\n", encoding="ascii")


def write_config(options: Mapping[str, str], path: Path, *, header: str) -> None:
    """Write an SU2 config: ``%`` header lines, then one ``KEY= value`` per option."""
    lines = [f"% {h}" for h in header.splitlines()] + [f"{k}= {v}" for k, v in options.items()]
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def read_csv_columns(path: Path, required: Sequence[str]) -> dict[str, FArr]:
    """Numeric columns of an SU2 CSV output, matched by header name (case-insensitive).

    Returns the columns keyed by the names asked for. Raises MadPhyError naming the missing
    columns and the ones found.
    """
    with Path(path).open(newline="", encoding="utf-8") as f:
        rows = [[c.strip().strip('"') for c in row] for row in csv.reader(f) if row]
    if not rows:
        raise MadPhyError(f"{path}: empty CSV file")
    index = {name.lower(): k for k, name in enumerate(rows[0])}
    missing = [n for n in required if n.lower() not in index]
    if missing:
        raise MadPhyError(
            f"{path}: column(s) {', '.join(missing)} not found; found {', '.join(rows[0])}"
        )
    try:
        data = np.array([[float(c) for c in row] for row in rows[1:]], dtype=np.float64)
    except ValueError as exc:
        raise MadPhyError(f"{path}: non-numeric value ({exc})") from exc
    if data.size == 0:
        raise MadPhyError(f"{path}: no data rows")
    return {n: data[:, index[n.lower()]] for n in required}
