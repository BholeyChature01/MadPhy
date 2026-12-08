"""Sourced, temperature-dependent material property tables (CLAUDE.md §5 materials DB).

Each material is a JSON file in this folder. Every property section (any top-level object with
``points``) has a unit, a temperature unit and points, and may carry its own ``citation`` (or
``citations``, a list, when a table is spliced from several sources: the first is the main one,
the note says which range each covers), ``condition`` and ``note``; otherwise the file's
top-level ones apply. Queries outside a
property's sourced range raise; there is no extrapolation. Sources are also listed in
``docs/data_sources.md``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from madphy.core.errors import MadPhyError
from madphy.core.provenance import Citation
from madphy.core.units import Q_, Quantity

__all__ = ["MaterialError", "MaterialTable", "PropertyTable", "load_material"]

_DIR = Path(__file__).parent


class MaterialError(MadPhyError, ValueError):
    """Unknown material or property, or a property asked for outside its sourced range."""


@dataclass(frozen=True)
class PropertyTable:
    """One property against temperature, linearly interpolated between sourced points."""

    material: str
    name: str
    unit: str
    condition: str
    note: str
    citation: Citation
    temperature_k: tuple[float, ...]
    values: tuple[float, ...]
    more_citations: tuple[Citation, ...] = ()  # further sources of a spliced table

    def at(self, temperature: Quantity) -> Quantity:
        """Scalar or array temperature in; the same shape out."""
        t = np.asarray(temperature.m_as("K"), dtype=float)
        lo, hi = self.temperature_k[0], self.temperature_k[-1]
        if t.size and not (lo <= t.min() and t.max() <= hi):
            bad = t.min() if t.min() < lo else t.max()
            raise MaterialError(
                f"{self.material} {self.name}: temperature {bad:.1f} K is outside the sourced "
                f"range {lo:.1f}-{hi:.1f} K ({self.citation.short()})"
            )
        v = np.interp(t, self.temperature_k, self.values)
        return Q_(float(v) if v.ndim == 0 else v, self.unit)


@dataclass(frozen=True)
class MaterialTable:
    name: str
    title: str
    properties: Mapping[str, PropertyTable]

    def table(self, prop: str) -> PropertyTable:
        if prop not in self.properties:
            raise MaterialError(
                f"{self.name}: no sourced {prop} data (has: {', '.join(sorted(self.properties))})"
            )
        return self.properties[prop]

    def value(self, prop: str, temperature: Quantity) -> Quantity:
        return self.table(prop).at(temperature)

    def conductivity(self, temperature: Quantity) -> Quantity:
        return self.value("conductivity", temperature)


def _section(material: str, prop: str, s: dict[str, Any], top: dict[str, Any]) -> PropertyTable:
    pts = sorted((float(Q_(t, s["temperature_unit"]).m_as("K")), float(v)) for t, v in s["points"])
    cites = [Citation.model_validate(c) for c in s.get("citations", [])] or [
        Citation.model_validate(s.get("citation", top.get("citation")))
    ]
    return PropertyTable(
        material=material,
        name=prop,
        unit=s["unit"],
        condition=s.get("condition", top["condition"]),
        note=s.get("note", top["note"]),
        citation=cites[0],
        temperature_k=tuple(t for t, _ in pts),
        values=tuple(v for _, v in pts),
        more_citations=tuple(cites[1:]),
    )


def load_material(name: str) -> MaterialTable:
    path = _DIR / f"{name}.json"
    if not name.isidentifier() or not path.is_file():  # names come from specs: no paths
        known = sorted(p.stem for p in _DIR.glob("*.json"))
        raise MaterialError(f"unknown material {name!r}; known: {', '.join(known)}")
    data = json.loads(path.read_text(encoding="utf-8"))
    props = {
        k: _section(name, k, v, data)
        for k, v in data.items()
        if isinstance(v, dict) and "points" in v
    }
    return MaterialTable(name=name, title=data["title"], properties=props)
