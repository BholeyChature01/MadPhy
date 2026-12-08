"""Choose PicoGK or CadQuery for a build (ADR-0003 decision).

PicoGK is used unless CadQuery is requested, or PicoGK's predicted peak memory exceeds the
budget. The prediction is an empirical fit to builds measured during the kernel evaluation;
the watchdog in :mod:`madphy.geometry.watchdog` is the hard limit if the prediction is wrong.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from madphy.core.errors import GeometryError
from madphy.core.units import magnitude_in
from madphy.geometry.project import GeometrySettings, Kernel

__all__ = ["BUDGET_FRACTION", "Choice", "choose_backend", "predict_picogk_peak_gb"]

# Default budget is this share of physical RAM. A safety setting, not physics.
BUDGET_FRACTION = 0.6

# Measured peak working set of the PicoGK helper on the benchmark section, cases A and B alike
# (prototypes/kernel_eval/results/summary.md): (voxel size mm, peak GB).
_CAL_COARSE = (0.2, 1.0)
_CAL_FINE = (0.1, 7.2)
_EXPONENT = math.log(_CAL_FINE[1] / _CAL_COARSE[1]) / math.log(_CAL_COARSE[0] / _CAL_FINE[0])


# Size law at 0.2 mm, fitted (log-log least squares) to four PicoGK builds against their surface
# area (Solids.surface_area(); mesh area for the benchmark section), (area mm^2, peak GB):
# benchmark section (83.4e3, 0.98), plain kerolox bell (242.6e3, 3.58), plain aerospike
# (35.7e3, 0.88), featured kerolox engine with 90 channels (521.8e3, 5.04). The fit is off by
# -17 % to +40 % on those four.
_AREA_REF_MM2 = 100e3
_AREA_PEAK_GB = 1.561  # at _AREA_REF_MM2 and 0.2 mm
_AREA_EXPONENT = 0.7262


def predict_picogk_peak_gb(voxel_mm: float, area_mm2: float | None = None) -> float:
    """Predicted peak memory of a PicoGK build: of the benchmark section (its own two measured
    points) when ``area_mm2`` is None, else of a geometry with that surface area.

    shortcut: the area law is a fit to four builds on one laptop (-17 % to +40 %), with the
    voxel-size exponent taken from the benchmark section alone; refit from logged builds (each
    geometry.json records the peak) when more exist. The watchdog still enforces the budget.
    """
    v0, m0 = _CAL_FINE
    voxel_factor = (v0 / voxel_mm) ** _EXPONENT
    if area_mm2 is None:
        return float(m0 * voxel_factor)
    at_02 = _AREA_PEAK_GB * (area_mm2 / _AREA_REF_MM2) ** _AREA_EXPONENT
    return float(at_02 * voxel_factor / (v0 / _CAL_COARSE[0]) ** _EXPONENT)


@dataclass(frozen=True)
class Choice:
    backend: Kernel
    reason: str
    fallback: bool
    predicted_peak_gb: float | None
    budget_gb: float


def choose_backend(
    settings: GeometrySettings, budget_gb: float, area_mm2: float | None = None
) -> Choice:
    """``area_mm2``: the geometry's surface area (None: the benchmark section)."""
    if settings.kernel == "cadquery":
        return Choice("cadquery", "CadQuery requested", False, None, budget_gb)
    pred = predict_picogk_peak_gb(magnitude_in(settings.voxel_size, "mm"), area_mm2)
    msg = f"PicoGK predicted peak {pred:.1f} GB"
    if pred <= budget_gb:
        reason = f"{msg} is within the {budget_gb:.1f} GB budget"
        return Choice("picogk", reason, False, pred, budget_gb)
    if settings.fallback_to_cadquery:
        reason = f"{msg} exceeds the {budget_gb:.1f} GB budget; fell back to CadQuery"
        return Choice("cadquery", reason, True, pred, budget_gb)
    raise GeometryError(
        f"{msg} exceeds the {budget_gb:.1f} GB budget and CadQuery fallback is off; "
        "use larger voxels, raise the budget, or allow the fallback"
    )
