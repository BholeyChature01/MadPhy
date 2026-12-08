"""Kernel choice: PicoGK first, CadQuery when PicoGK is predicted to exceed the memory budget."""

from __future__ import annotations

import pytest

from madphy.core.errors import GeometryError
from madphy.geometry.kernel_choice import choose_backend, predict_picogk_peak_gb
from madphy.geometry.project import GeometrySettings


@pytest.mark.parametrize(("voxel_mm", "measured_gb"), [(0.2, 1.0), (0.1, 7.2)])
def test_prediction_reproduces_calibration(voxel_mm: float, measured_gb: float) -> None:
    assert predict_picogk_peak_gb(voxel_mm) == pytest.approx(measured_gb, rel=0.05)


def test_prediction_rises_as_voxels_shrink() -> None:
    sizes = [0.4, 0.2, 0.1, 0.05]
    preds = [predict_picogk_peak_gb(v) for v in sizes]
    assert preds == sorted(preds)
    assert preds[-1] > 17  # 0.05 mm crashed above ~17 GB in the evaluation


def test_picogk_within_budget() -> None:
    c = choose_backend(GeometrySettings(), budget_gb=14.0)
    assert c.backend == "picogk"
    assert c.fallback is False
    assert c.predicted_peak_gb == pytest.approx(7.2, rel=0.05)


def test_over_budget_falls_back_to_cadquery() -> None:
    s = GeometrySettings.model_validate({"voxel_size": "0.05 mm"})
    c = choose_backend(s, budget_gb=14.0)
    assert c.backend == "cadquery"
    assert c.fallback is True
    assert "exceeds" in c.reason and "14.0 GB" in c.reason


def test_over_budget_without_fallback_is_an_error() -> None:
    s = GeometrySettings.model_validate({"voxel_size": "0.05 mm", "fallback_to_cadquery": False})
    with pytest.raises(GeometryError, match="exceeds"):
        choose_backend(s, budget_gb=14.0)


def test_cadquery_requested() -> None:
    c = choose_backend(GeometrySettings(kernel="cadquery"), budget_gb=14.0)
    assert (c.backend, c.fallback, c.predicted_peak_gb) == ("cadquery", False, None)


# Engine builds measured at 0.2 mm (PicoGK peak working set) against Solids.surface_area():
# plain kerolox bell 242.6e3 mm2 -> 3.58 GB, plain aerospike 35.7e3 -> 0.88 GB,
# featured kerolox engine (90 channels) 521.8e3 -> 5.04 GB.
@pytest.mark.parametrize(
    ("area_mm2", "measured_gb", "rel"),
    [(521.8e3, 5.04, 0.30), (242.6e3, 3.58, 0.30), (35.7e3, 0.88, 0.30)],
)
def test_area_prediction_against_engine_builds(
    area_mm2: float, measured_gb: float, rel: float
) -> None:
    assert predict_picogk_peak_gb(0.2, area_mm2) == pytest.approx(measured_gb, rel=rel)


def test_area_prediction_scales_with_voxels_like_the_benchmark() -> None:
    a = 500e3
    ratio = predict_picogk_peak_gb(0.1, a) / predict_picogk_peak_gb(0.2, a)
    assert ratio == pytest.approx(predict_picogk_peak_gb(0.1) / predict_picogk_peak_gb(0.2))


def test_choice_uses_the_geometry_area() -> None:
    s = GeometrySettings.model_validate({"voxel_size": "0.2 mm"})
    c = choose_backend(s, budget_gb=4.0, area_mm2=521.8e3)
    assert c.backend == "cadquery" and c.predicted_peak_gb is not None and c.predicted_peak_gb > 4.0
