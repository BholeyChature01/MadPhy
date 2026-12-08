"""Phase 2 published nozzle benchmarks run straight on the MOC designers.

RP-1104 (bell) is plotted at gamma = 1.2, a perfect gas; the design path takes gamma from CEA,
so these cases call the designers directly. Errors are printed (``-s``) and the stored
tolerance is the one achieved (CLAUDE.md §9).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from madphy.core.units import Q_
from rocket_engine.benchmarks import CASES_DIR
from rocket_engine.gasdyn.isentropic import mach_from_area_ratio
from rocket_engine.nozzle.moc import minimum_length_nozzle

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
