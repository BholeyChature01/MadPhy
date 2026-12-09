"""SU2 native mesh/config writer and CSV reader (madphy.export.su2)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from madphy.core.errors import MadPhyError
from madphy.export.su2 import axis_wall_mesh, read_csv_columns, write_config, write_mesh


def _mesh():  # type: ignore[no-untyped-def]
    return axis_wall_mesh(np.array([0.0, 1.0, 2.0]), np.array([1.0, 1.0, 2.0]), n_radial=2)


def test_axis_wall_mesh_counts_and_positive_areas() -> None:
    m = _mesh()
    assert m.points.shape == (9, 2) and m.quads.shape == (4, 4)
    p = m.points[m.quads]  # (cells, 4, 2): counter-clockwise => positive shoelace area
    x, y = p[..., 0], p[..., 1]
    area = 0.5 * np.sum(x * np.roll(y, -1, axis=1) - np.roll(x, -1, axis=1) * y, axis=1)
    assert np.all(area > 0)


def test_axis_wall_mesh_markers() -> None:
    m = _mesh()
    assert set(m.markers) == {"inlet", "outlet", "wall", "axis"}
    assert all(len(e) == 2 for e in m.markers.values())
    assert np.all(m.points[m.markers["axis"]][..., 1] == 0.0)
    assert np.all(m.points[m.markers["inlet"]][..., 0] == 0.0)
    assert np.all(m.points[m.markers["outlet"]][..., 0] == 2.0)
    wall = m.points[m.markers["wall"]]
    assert np.allclose(wall[..., 1], np.interp(wall[..., 0], [0, 1, 2], [1, 1, 2]))


@pytest.mark.parametrize(
    ("x", "r", "n", "match"),
    [
        ([0.0, 1.0, 1.0], [1.0, 1.0, 1.0], 2, "increasing"),
        ([0.0, 1.0, 2.0], [1.0, 0.0, 1.0], 2, "radius"),
        ([0.0, 1.0, 2.0], [1.0, 1.0, 1.0], 0, "n_radial"),
    ],
)
def test_axis_wall_mesh_rejects_bad_input(
    x: list[float], r: list[float], n: int, match: str
) -> None:
    with pytest.raises(MadPhyError, match=match):
        axis_wall_mesh(np.array(x), np.array(r), n_radial=n)


def test_write_mesh_su2_native_format(tmp_path: Path) -> None:
    path = tmp_path / "m.su2"
    write_mesh(_mesh(), path)
    lines = path.read_text(encoding="ascii").splitlines()
    assert lines[0] == "NDIME= 2"
    assert lines[1] == "NELEM= 4"
    assert lines[2].split()[0] == "9" and len(lines[2].split()) == 6  # type, 4 nodes, index
    i = lines.index("NPOIN= 9")
    assert len(lines[i + 1].split()) == 3  # x y index
    j = lines.index("NMARK= 4")
    tags = [ln.split("= ")[1] for ln in lines[j:] if ln.startswith("MARKER_TAG=")]
    assert sorted(tags) == ["axis", "inlet", "outlet", "wall"]
    k = lines.index("MARKER_TAG= axis")
    assert lines[k + 1] == "MARKER_ELEMS= 2" and lines[k + 2].split()[0] == "3"


def test_write_config(tmp_path: Path) -> None:
    path = tmp_path / "c.cfg"
    write_config({"SOLVER": "EULER", "MARKER_SYM": "( axis )"}, path, header="made by a test")
    text = path.read_text(encoding="ascii")
    assert text.startswith("% made by a test\n")
    assert "SOLVER= EULER\n" in text and "MARKER_SYM= ( axis )\n" in text


def test_read_csv_columns_matches_quoted_headers_case_insensitively(tmp_path: Path) -> None:
    path = tmp_path / "s.csv"
    path.write_text('"PointID","x","y","Pressure"\n0, 1.0, 2.0, 3.0\n1, 4.0, 5.0, 6.0\n')
    cols = read_csv_columns(path, ["X", "pressure"])
    assert list(cols["pressure"]) == [3.0, 6.0] and list(cols["X"]) == [1.0, 4.0]


def test_read_csv_columns_names_what_it_found(tmp_path: Path) -> None:
    path = tmp_path / "s.csv"
    path.write_text('"PointID","x"\n0, 1.0\n')
    with pytest.raises(MadPhyError, match=r"Density.*found.*PointID"):
        read_csv_columns(path, ["Density"])
