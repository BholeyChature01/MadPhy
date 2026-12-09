"""Phase 6 assembly: spec section, layout (positions and clearances) and the fit check."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from madphy.core.provenance import NotComputed
from madphy.core.verification import CheckStatus, run_checks
from madphy.geometry.parts import ChannelArray, Hole, RevolvedPart
from rocket_engine.geometry.layout import layout
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"

ASSEMBLY: dict[str, Any] = {
    "manufacturing_rules": "lpbf_gradl2022",
    "coolant_manifold": {"height": "3 mm", "length": "8 mm", "port_diameter": "4 mm"},
    "injector": {
        "face_thickness": "5 mm",
        "element_ring_radius": "24 mm",
        "impingement_half_angle": "30 deg",
        "impingement_distance": "6 mm",
        "fuel_manifold_width": "6 mm",
        "fuel_manifold_height": "10 mm",
        "manifold_separation": "3 mm",
        "oxidizer_dome_height": "8 mm",
        "oxidizer_dome_radius": "45 mm",
        "back_wall_thickness": "5 mm",
        "fuel_port_diameter": "8 mm",
        "oxidizer_port_diameter": "8 mm",
    },
    "chamber_pressure_port": {"diameter": "1.5 mm", "radius": "40 mm"},
    "flange": {
        "outer_radius": "68 mm",
        "thickness": "6 mm",
        "bolt_count": 8,
        "bolt_circle_radius": "61 mm",
        "bolt_hole_diameter": "5.5 mm",
    },
}


def _data(**injector: Any) -> dict[str, Any]:
    data = json.loads((EXAMPLES / "kerolox_5kN_bell" / "spec.json").read_text(encoding="utf-8"))
    asm = copy.deepcopy(ASSEMBLY)
    asm["injector"] |= injector
    data["assembly"] = asm
    return data


def _design(**injector: Any) -> Any:
    return PLUGIN.design(RocketEngineSpec.model_validate(_data(**injector)))


def _status(d: Any, check: str) -> Any:
    (r,) = [r for r in run_checks(d, PLUGIN.checks()).results if r.check_id.endswith(check)]
    return r


@pytest.fixture(scope="module")
def kerolox() -> Any:
    return _design()


def test_assembly_needs_cooling_and_injector() -> None:
    for drop in ("injector", "cooling"):
        data = _data()
        if drop == "injector":
            del data["injector"]
        else:
            del data["nozzle"]["cooling"]
        with pytest.raises(ValidationError, match="assembly needs"):
            RocketEngineSpec.model_validate(data)


@pytest.mark.parametrize(
    ("group", "key", "value"),
    [
        ("injector", "face_thickness", "0 mm"),
        ("injector", "impingement_half_angle", "90 deg"),
        ("coolant_manifold", "height", "-1 mm"),
    ],
)
def test_assembly_inputs_validated(group: str, key: str, value: str) -> None:
    data = _data()
    data["assembly"][group][key] = value
    with pytest.raises(ValidationError):
        RocketEngineSpec.model_validate(data)


def test_layout_clearances_by_hand(kerolox: Any) -> None:
    c = kerolox.card
    d_f = c["fuel_hole_diameter"].quantity.m_as("mm")
    d_o = c["oxidizer_hole_diameter"].quantity.m_as("mm")
    lay = layout(kerolox)
    s = 6.0 * math.tan(math.radians(30))
    assert lay.oxidizer_offset == pytest.approx(s)
    cl = lay.clearances
    assert cl["fuel and oxidizer holes at the face"] == pytest.approx(s - (d_f + d_o) / 2)
    # nearest groove corner to the outer oxidizer hole is at the face side of the groove
    off = s + 5.0 * math.tan(math.radians(30))
    expect = (off - 3.0) * math.cos(math.radians(30)) - d_o / 2
    assert cl["oxidizer hole to fuel manifold"] == pytest.approx(expect)
    n = 12
    adjacent = min(
        2 * 24 * math.sin(math.pi / n) - d_f,
        2 * (24 - s) * math.sin(math.pi / n) - d_o,
        2 * (24 + s) * math.sin(math.pi / n) - d_o,
    )
    assert cl["adjacent injector elements"] == pytest.approx(adjacent)
    assert min(cl.values()) >= 0, cl
    assert _status(kerolox, "assembly_features_fit").status == CheckStatus.PASS


def test_layout_solids_are_one_body_with_every_feature(kerolox: Any) -> None:
    sol = layout(kerolox).solids
    assert [p.name for p in sol.parts] == ["thrust_chamber", "injector_body", "flange"]
    assert sol.components() == 1
    kinds = [type(c) for c in sol.cuts]
    assert kinds.count(ChannelArray) == 1 and kinds.count(RevolvedPart) == 4  # 2 coolant + 2 inj
    holes = [c.name for c in sol.cuts if isinstance(c, Hole)]
    assert sum(h.startswith("fuel_hole") for h in holes) == 12
    assert sum(h.startswith("oxidizer_hole") for h in holes) == 24
    assert sum(h.startswith("bolt") for h in holes) == 8
    for name in ("coolant_inlet_port", "coolant_outlet_port", "fuel_port", "oxidizer_port"):
        assert name in holes
    (ch,) = [c for c in sol.cuts if isinstance(c, ChannelArray)]
    assert ch.count == 121 and ch.rib_width == pytest.approx(1.0)


def test_channel_floor_follows_the_wall_at_liner_depth(kerolox: Any) -> None:
    import numpy as np

    from rocket_engine.geometry.layout import CHORD_TOLERANCE_MM

    lay = layout(kerolox)
    (ch,) = [c for c in lay.solids.cuts if isinstance(c, ChannelArray)]
    m = (lay.xw >= ch.x[0]) & (lay.xw <= ch.x[-1])
    x = lay.xw[m]
    floor = lay.rw[m] + lay.tl * lay.sec[m]
    assert np.abs(np.interp(x, ch.x, ch.r_in) - floor).max() <= CHORD_TOLERANCE_MM + 1e-9
    assert len(ch.x) < 60  # straight runs need only their ends (CadQuery memory)


def test_am_checks_on_the_kerolox_layout(kerolox: Any) -> None:
    lay = layout(kerolox)
    # the declared passages are exactly the cuts that get built
    assert lay.features.passages == {c.name for c in lay.solids.cuts}
    assert _status(kerolox, "am_min_feature").status == CheckStatus.PASS
    assert _status(kerolox, "am_powder_removal").status == CheckStatus.PASS
    assert _status(kerolox, "am_overhang_angle").status == CheckStatus.WARN
    assert _status(kerolox, "lpbf_gradl2022.am_min_feature").status == CheckStatus.PASS


def test_manufacturing_rules_must_name_a_rules_file() -> None:
    data = _data()
    data["assembly"]["manufacturing_rules"] = "unobtainium_printing"
    with pytest.raises(ValidationError, match="lpbf_gradl2022"):
        RocketEngineSpec.model_validate(data)
    del data["assembly"]["manufacturing_rules"]
    with pytest.raises(ValidationError, match="manufacturing_rules"):
        RocketEngineSpec.model_validate(data)


def test_thin_clearance_fails_the_am_minimum_feature() -> None:
    # s = 4.6 tan 30 = 2.656 mm leaves 0.10 mm between fuel and oxidizer holes: fits, too thin
    d = _design(impingement_distance="4.6 mm")
    assert _status(d, "assembly_features_fit").status == CheckStatus.PASS
    r = _status(d, "am_min_feature")
    assert r.status == CheckStatus.FAIL and "fuel and oxidizer holes at the face" in r.message


def test_layout_not_computed_when_an_upstream_model_fails() -> None:
    data = _data()
    data["nozzle"]["cooling"]["channel_height"] = "0.15 mm"  # march fails -> no injector sizing
    d = PLUGIN.design(RocketEngineSpec.model_validate(data))
    r = _status(d, "assembly_features_fit")
    assert r.status == CheckStatus.NOT_APPLICABLE and "not computed" in r.message


def test_crowded_injector_fails_the_fit_check() -> None:
    d = _design(impingement_distance="1 mm")  # oxidizer holes overlap the fuel hole
    r = _status(d, "assembly_features_fit")
    assert r.status == CheckStatus.FAIL and "fuel and oxidizer holes at the face" in r.message


def test_no_assembly_section_is_not_computed() -> None:
    data = _data()
    del data["assembly"]
    d = PLUGIN.design(RocketEngineSpec.model_validate(data))
    assert isinstance(d.card["assembly"], NotComputed)
    assert _status(d, "assembly_features_fit").status == CheckStatus.NOT_APPLICABLE
    assert _status(d, "am_min_feature").status == CheckStatus.NOT_APPLICABLE


@pytest.mark.slow
@pytest.mark.parametrize(("kernel", "voxel"), [("cadquery", "0.2 mm"), ("picogk", "0.2 mm")])
def test_kerolox_engine_builds_as_one_watertight_body(
    kernel: str, voxel: str, kerolox: Any, tmp_path: Path
) -> None:
    import shutil

    from madphy.geometry.build import build_parts
    from madphy.geometry.project import GeometrySettings
    from rocket_engine.geometry import engine_parts

    if kernel == "cadquery":
        pytest.importorskip("cadquery")
    elif shutil.which("dotnet") is None:
        pytest.skip("needs the .NET 10 SDK")
    settings = GeometrySettings.model_validate(
        {"kernel": kernel, "voxel_size": voxel, "fallback_to_cadquery": False}
    )
    res = build_parts(engine_parts(kerolox), settings, tmp_path / "engine", label="kerolox")
    mc = res.summary["mesh_check"]
    assert res.ok, res.summary["attempts"]
    # one body; PicoGK may leave shells enclosing less than one voxel (ADR-0003, slivers)
    assert mc["watertight"] and mc["components_ok"]
    assert mc["components"] - mc["slivers_ignored"] == 1
