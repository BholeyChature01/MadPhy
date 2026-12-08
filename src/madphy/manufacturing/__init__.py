"""Manufacturing rules and checks (CLAUDE.md §8), domain-agnostic.

A rules file (``rules/<name>.json``) holds the machine-readable constraints of one process and
material basis, each with a citation, plus the rules it does not specify and why. A plugin
feeds the checks with its own :class:`Features`: named feature sizes (walls, channels, holes,
clearances) and the internal passages with the links between them.

Checks, run on every design that has features:

* ``am_min_feature`` (ERROR): every feature size >= the rules' minimum feature.
* ``am_powder_removal`` (ERROR): every internal passage connects to ``"outside"`` through the
  declared links, so powder can leave (CLAUDE.md §8 "powder removal paths"). This checks the
  layout as declared; the build's mesh check (one connected component) is the evidence on the
  actual geometry. Whether a path is wide or straight enough to clear is not checked.
* one WARNING per rule the file does not specify (for example overhang): "not checked".
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from madphy.core.design import Design
from madphy.core.errors import MadPhyError
from madphy.core.provenance import Citation
from madphy.core.units import Q_, Length
from madphy.core.verification import Check, CheckCategory, Outcome, Severity

__all__ = [
    "OUTSIDE",
    "Features",
    "ManufacturingError",
    "ProcessRules",
    "list_rules",
    "load_rules",
    "manufacturing_checks",
]

_DIR = Path(__file__).parent / "rules"
OUTSIDE = "outside"


class ManufacturingError(MadPhyError, ValueError):
    """Unknown or malformed rules file."""


class ProcessRules(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str
    process: str
    material_basis: str
    min_feature: Length
    min_feature_note: str
    citation: Citation
    not_specified: dict[str, str]


def list_rules() -> list[str]:
    """Names of the rules files (what a spec may name)."""
    return sorted(p.stem for p in _DIR.glob("*.json"))


def load_rules(name: str) -> ProcessRules:
    path = _DIR / f"{name}.json"
    if not name.isidentifier() or not path.is_file():  # names may come from specs: no paths
        known = ", ".join(list_rules())
        raise ManufacturingError(f"unknown manufacturing rules {name!r}; known: {known}")
    return ProcessRules.model_validate(json.loads(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Features:
    """What a plugin's design exposes to the manufacturing checks. Sizes in mm."""

    sizes: dict[str, float]
    passages: set[str] = field(default_factory=set)
    links: list[tuple[str, str]] = field(default_factory=list)  # undirected; OUTSIDE is a node


def _reachable(links: list[tuple[str, str]]) -> set[str]:
    adj: dict[str, set[str]] = {}
    for a, b in links:
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    seen, todo = {OUTSIDE}, [OUTSIDE]
    while todo:
        for n in adj.get(todo.pop(), set()) - seen:
            seen.add(n)
            todo.append(n)
    return seen


def manufacturing_checks(
    rules: ProcessRules, features: Callable[[Design], Features | None], prefix: str
) -> list[Check]:
    """The checks above, as ``<prefix>.am_*``; ``features`` returns None when not applicable."""
    basis = f"{rules.process}, {rules.material_basis} basis"
    none = Outcome(passed=None, message="no manufacturing features on this design")

    def min_feature(d: Design) -> Outcome:
        f = features(d)
        if f is None:
            return none
        lim = rules.min_feature.m_as("mm")
        name, size = min(f.sizes.items(), key=lambda kv: kv[1])
        small = sorted(k for k, v in f.sizes.items() if v < lim)
        return Outcome(
            passed=not small,
            message=f"smallest feature {size:.3g} mm ({name}) vs {lim:.3g} mm ({basis})"
            + (f"; below: {', '.join(small)}" if small else ""),
            measured=Q_(size, "mm"),
            limit=f">= {lim:g} mm",
        )

    def powder(d: Design) -> Outcome:
        f = features(d)
        if f is None:
            return none
        shut = sorted(f.passages - _reachable(f.links))
        return Outcome(
            passed=not shut,
            message=(
                f"enclosed (no path to the outside): {', '.join(shut)}"
                if shut
                else f"all {len(f.passages)} internal passages open to the outside"
            ),
        )

    def unspecified(rule: str, reason: str) -> Callable[[Design], Outcome]:
        def fn(d: Design) -> Outcome:
            if features(d) is None:
                return none
            return Outcome(passed=False, message=f"{rule} not checked: {reason} ({basis})")

        return fn

    cite = (rules.citation,)
    checks = [
        Check(
            f"{prefix}.am_min_feature",
            f"Every wall, channel, hole and clearance >= the {rules.process} minimum feature",
            CheckCategory.MARGIN,
            Severity.ERROR,
            min_feature,
            cite,
        ),
        Check(
            f"{prefix}.am_powder_removal",
            "Every internal passage opens to the outside (powder removal)",
            CheckCategory.CONSISTENCY,
            Severity.ERROR,
            powder,
            (),
        ),
    ]
    for rule, reason in rules.not_specified.items():
        checks.append(
            Check(
                f"{prefix}.am_{rule.replace(' ', '_')}",
                f"{rules.process} {rule}",
                CheckCategory.SANITY,
                Severity.WARNING,
                unspecified(rule, reason),
                (),
            )
        )
    return checks
