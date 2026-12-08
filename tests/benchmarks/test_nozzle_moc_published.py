"""Phase 2 published nozzle benchmarks run straight on the MOC designers.

RP-1104 (bell) is plotted at gamma = 1.2, a perfect gas; the design path takes gamma from CEA,
so these cases call the designers directly. Errors are printed (``-s``) and the stored
tolerance is the one achieved (CLAUDE.md §9).
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pytest

from madphy.core.units import Q_
from rocket_engine.benchmarks import CASES_DIR
from rocket_engine.gasdyn.isentropic import _area_ratio, mach_from_area_ratio
from rocket_engine.nozzle.moc import ideal_plug, minimum_length_nozzle

pytestmark = pytest.mark.benchmark


def _case(name: str) -> Any:
    return json.loads((CASES_DIR / "nozzle_moc" / name).read_text(encoding="utf-8"))


BELL = _case("rp1104_fig2.json")


@pytest.mark.parametrize("p", BELL["points"], ids=lambda p: f"A_D={p['area_ratio']}")
def test_minimum_length_bell_vs_rp1104_fig2(p: dict[str, Any]) -> None:
    g = BELL["gamma"]
    m = mach_from_area_ratio(Q_(p["area_ratio"], ""), Q_(g, ""), "supersonic").m_as("")
    nz = minimum_length_nozzle(m, g, axisymmetric=BELL["axisymmetric"])
    length = (nz.x[-1] - nz.x[0]) / (2.0 * nz.y[0])  # throat radius is the unit length
    ref = p["length_over_throat_diameter"]
    print(f"RP-1104 A_D={p['area_ratio']}: L/D_t {length:.3f} vs {ref} ({length / ref - 1:+.2%})")
    assert length == pytest.approx(ref, rel=BELL["rel_tol"])


PLUG = _case("mueller1971_planar_plug.json")


def test_planar_plug_vs_mueller1971_table2() -> None:
    """Ideal planar plug at M 2 against Mueller, Sule & Hall (1971) Table II: no fitted
    parameter (scale from the stated throat gap, throat where the contour reaches y_B)."""
    g, me = PLUG["gamma"], PLUG["mach_exit"]
    p = ideal_plug(me, g, axisymmetric=PLUG["axisymmetric"], n_char=200)
    lip = PLUG["throat_gap_in"] * _area_ratio(me, g)  # lip half-height [in]
    xd, yd = np.array(PLUG["table2"]["x_in"]), np.array(PLUG["table2"]["y_in"])
    tail = slice(int(np.argmax(yd)), None)  # the expansion side, y falling to the base
    x_throat = float(np.interp(-p.y[0] * lip, -yd[tail], xd[tail]))
    xi, yi = x_throat + (p.x - p.x[0]) * lip, p.y * lip
    down = xd >= x_throat
    dy = np.interp(xd[down], xi, yi) - yd[down]
    trunc = (xd[-1] - x_throat) / (xi[-1] - xi[0])
    print(f"Mueller 1971 plug: max |dy| {np.max(np.abs(dy)):.4f} in over {down.sum()} points "
          f"(throat gap {PLUG['throat_gap_in']} in); truncation {trunc:.3f} vs stated "
          f"{PLUG['stated_truncation_fraction']}")  # fmt: skip
    got = PLUG["achieved"]
    assert got, "no achieved values stored"
    assert float(np.max(np.abs(dy))) == pytest.approx(got["max_abs_dy_in"], abs=1e-4)
    assert trunc == pytest.approx(got["truncation_fraction"], abs=1e-3)
