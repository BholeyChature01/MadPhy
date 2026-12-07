"""Geometry project file: which benchmark case to build, with which kernel and voxel size.

ADR-0003: PicoGK (voxels) is the primary kernel. CadQuery is used when it is requested, or
when PicoGK is predicted to exceed the memory budget (see :mod:`madphy.geometry.kernel_choice`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from madphy.core.spec import SpecBase, load_spec
from madphy.core.units import Q_, Length, Quantity

__all__ = ["BenchmarkProject", "GeometrySettings", "Kernel", "load_project", "save_project"]

Kernel = Literal["picogk", "cadquery"]

# Fewer stations let the lofted channels cut through the 0.8 mm liner (ADR-0003, finding 6).
MIN_LOFT_STATIONS = 24


class GeometrySettings(BaseModel):
    """Kernel and resolution settings. Safety settings, not physics."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kernel: Kernel = "picogk"
    voxel_size: Length = Q_(0.1, "mm")
    stl_tolerance: Length = Q_(0.01, "mm")
    loft_stations: int = Field(MIN_LOFT_STATIONS, ge=MIN_LOFT_STATIONS)
    memory_budget_gb: float | None = Field(None, gt=0)  # None: 60 % of physical RAM
    fallback_to_cadquery: bool = True

    @field_validator("voxel_size", "stl_tolerance")
    @classmethod
    def _positive(cls, v: Quantity) -> Quantity:
        if v.magnitude <= 0:
            raise ValueError(f"must be > 0, got {v}")
        return v


class BenchmarkProject(SpecBase):
    """Builds the ADR-0003 benchmark nozzle section (test geometry, not a design)."""

    DOMAIN: ClassVar[str] = "geometry_benchmark"
    SCHEMA_VERSION: ClassVar[str] = "1"

    case: Literal["A", "B"] = "A"
    geometry: GeometrySettings = GeometrySettings()


def load_project(path: str | Path) -> BenchmarkProject:
    spec = load_spec(path, spec_models={BenchmarkProject.DOMAIN: BenchmarkProject})
    assert isinstance(spec, BenchmarkProject)
    return spec


def save_project(project: BenchmarkProject, path: str | Path) -> None:
    text = json.dumps(project.model_dump(mode="json"), indent=2) + "\n"
    Path(path).write_text(text, encoding="utf-8")
