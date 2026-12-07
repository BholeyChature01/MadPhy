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


def predict_picogk_peak_gb(voxel_mm: float) -> float:
    """Predicted peak memory of a PicoGK build of the benchmark section.

    shortcut: 2-point power-law fit on one geometry; recalibrate from logged builds when real
    engine geometry exists (the watchdog still enforces the budget).
    """
    v0, m0 = _CAL_FINE
    return float(m0 * (v0 / voxel_mm) ** _EXPONENT)


@dataclass(frozen=True)
class Choice:
    backend: Kernel
    reason: str
    fallback: bool
    predicted_peak_gb: float | None
    budget_gb: float


def choose_backend(settings: GeometrySettings, budget_gb: float) -> Choice:
    if settings.kernel == "cadquery":
        return Choice("cadquery", "CadQuery requested", False, None, budget_gb)
    pred = predict_picogk_peak_gb(magnitude_in(settings.voxel_size, "mm"))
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
