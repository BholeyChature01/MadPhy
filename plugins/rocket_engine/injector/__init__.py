"""Injector sizing (Phase 5): O-F-O triplet with real-fluid orifice flow."""

from rocket_engine.injector.design import INJECTOR_FAILED, design_injector
from rocket_engine.injector.models import (
    MODELS,
    hole_diameter,
    injection_area,
    injection_velocity,
    injector_choked,
    manifold_pressure,
    momentum_ratio,
    pressure_margin,
    triplet_oxidizer_hole_count,
)

__all__ = [
    "INJECTOR_FAILED",
    "MODELS",
    "design_injector",
    "hole_diameter",
    "injection_area",
    "injection_velocity",
    "injector_choked",
    "manifold_pressure",
    "momentum_ratio",
    "pressure_margin",
    "triplet_oxidizer_hole_count",
]
