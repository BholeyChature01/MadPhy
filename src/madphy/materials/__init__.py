"""Sourced, temperature-dependent material property tables (CLAUDE.md §5 materials DB).

Each table is a JSON file in this folder with a citation, the material condition, how the
values were obtained, and the valid temperature range. Queries outside the range raise; there is
no extrapolation. Sources are also listed in ``docs/data_sources.md``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from madphy.core.errors import MadPhyError
from madphy.core.provenance import Citation
from madphy.core.units import Q_, Quantity

__all__ = ["MaterialError", "MaterialTable", "load_material"]

_DIR = Path(__file__).parent


class MaterialError(MadPhyError, ValueError):
    """Unknown material, or a property asked for outside its sourced range."""


@dataclass(frozen=True)
class MaterialTable:
    """Thermal conductivity k(T), linearly interpolated between sourced points."""

    name: str
    title: str
    condition: str
    note: str
    citation: Citation
    temperature_k: tuple[float, ...]
    conductivity_w_mk: tuple[float, ...]

    def conductivity(self, temperature: Quantity) -> Quantity:
        t = float(temperature.m_as("K"))
        lo, hi = self.temperature_k[0], self.temperature_k[-1]
        if not lo <= t <= hi:
            raise MaterialError(
                f"{self.name}: temperature {t:.1f} K is outside the sourced range "
                f"{lo:.1f}-{hi:.1f} K ({self.citation.short()})"
            )
        k = float(np.interp(t, self.temperature_k, self.conductivity_w_mk))
        return Q_(k, "W/(m*K)")


def load_material(name: str) -> MaterialTable:
    path = _DIR / f"{name}.json"
    if not name.isidentifier() or not path.is_file():  # names come from specs: no paths
        known = sorted(p.stem for p in _DIR.glob("*.json"))
        raise MaterialError(f"unknown material {name!r}; known: {', '.join(known)}")
    data = json.loads(path.read_text(encoding="utf-8"))
    k = data["conductivity"]
    pts = sorted((float(Q_(t, k["temperature_unit"]).m_as("K")), float(v)) for t, v in k["points"])
    return MaterialTable(
        name=name,
        title=data["title"],
        condition=data["condition"],
        note=data["note"],
        citation=Citation.model_validate(data["citation"]),
        temperature_k=tuple(t for t, _ in pts),
        conductivity_w_mk=tuple(v for _, v in pts),
    )
