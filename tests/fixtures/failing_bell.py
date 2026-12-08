"""A bell spec that fails one ERROR check, for tests of the failed-checks paths."""

from __future__ import annotations

import json
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "kerolox_5kN_bell" / "spec.json"


def failing_bell_spec(tmp: Path) -> Path:
    """The kerolox example with a room-temperature-only yield override: the ~950 K liner is
    outside it, so ``structural_allowable_temperature`` fails (and nothing else does)."""
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    data["nozzle"]["cooling"]["structure"] |= {
        "yield_strength": "179 MPa",
        "yield_strength_temperature": "293 K",
    }
    path = tmp / "failing_bell.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path
