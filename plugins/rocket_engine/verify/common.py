"""Helpers shared by the rocket engine checks."""

from __future__ import annotations

from madphy.core.design import Design
from madphy.core.provenance import NotComputed, Value
from madphy.core.verification import Outcome


def value(design: Design, key: str) -> Value | None:
    """The card value under ``key``, or None when it is missing or not computed."""
    v = design.card.get(key)
    return v if isinstance(v, Value) else None


def skipped(design: Design, value_key: str, section: str) -> Outcome | None:
    """Not applicable when ``value_key`` is not on the card: the section's not-computed reason."""
    if value(design, value_key) is not None:
        return None
    entry = design.card.get(section)
    reason = entry.reason if isinstance(entry, NotComputed) else f"{section} not computed"
    return Outcome(passed=None, message=reason)
