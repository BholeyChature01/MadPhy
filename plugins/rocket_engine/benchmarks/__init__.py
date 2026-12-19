"""Published-case benchmarks (principles §9 layer 2, Phase 2 gate). One JSON file per case.

Drop a file into ``bell/`` or ``annular_aerospike/``; ``tests/benchmarks/test_published_cases.py``
runs every ``active`` case through ``design()`` and compares the card with the published values.
A ``pending`` case is listed but not run (for example while its numbers are being transcribed).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from madphy.core.provenance import Citation

__all__ = ["CASES_DIR", "BenchmarkCase", "Expected", "load_cases"]

CASES_DIR = Path(__file__).resolve().parent
_FROZEN = ConfigDict(frozen=True, extra="forbid")


class Expected(BaseModel):
    """A published value, its unit and the tolerance this case claims."""

    model_config = _FROZEN

    value: float
    unit: str
    rel_tol: float = Field(gt=0.0)
    source_locator: str = Field(min_length=1, description="table/figure/page of the value")


class BenchmarkCase(BaseModel):
    model_config = _FROZEN

    id: str = Field(min_length=1)
    nozzle_type: Literal["bell", "annular_aerospike"]
    status: Literal["pending", "active"]
    citation: Citation
    spec: dict[str, Any] = Field(description="a rocket_engine spec (schema 2) for the case")
    expected: dict[str, Expected] = Field(description="design-card key -> published value")
    note: str = ""


_SUBSYSTEMS = ("cooling", "injector", "structure", "feed", "nozzle_moc")


def load_cases(root: Path = CASES_DIR) -> list[tuple[Path, BenchmarkCase]]:
    """All case files under ``root/<nozzle_type>/*.json``, validated, sorted by path.

    ``cooling/``, ``injector/``, ``structure/``, ``feed/`` and ``nozzle_moc/`` hold cases with
    their own formats and tests.
    """
    out = []
    for path in sorted(p for p in root.glob("*/*.json") if p.parent.name not in _SUBSYSTEMS):
        case = BenchmarkCase.model_validate(json.loads(path.read_text(encoding="utf-8")))
        if case.nozzle_type != path.parent.name:
            raise ValueError(f"{path}: nozzle_type {case.nozzle_type!r} is in the wrong folder")
        out.append((path, case))
    return out
