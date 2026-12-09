"""Hardware test records and their comparison with a design run (Phase 8, CLAUDE.md §9 layer 3).

A test record (JSON, schema below) lists measured quantities by their design card key, each with
its value, uncertainty (or none: "unquantified") and method, plus the measured operating point
(spec inputs such as chamber pressure or mixture ratio). ``compare_test`` re-runs the design (it
must reproduce), and reports for each measurement: predicted, measured, error = predicted /
measured - 1, and whether |predicted - measured| lies within the stated uncertainty (taken as
given: the record says what coverage it uses). An operating point off the design point by more
than its uncertainty is flagged: the prediction is for the design point, so that comparison is
not like for like. Errors are reported as they are; nothing is calibrated or tuned here.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from pint.errors import DimensionalityError, UndefinedUnitError
from pydantic import BaseModel, ConfigDict, Field

from madphy.core.errors import MadPhyError
from madphy.core.provenance import NotComputed, Value
from madphy.core.run import load_run_design
from madphy.core.units import Q_

__all__ = ["HardwareComparison", "Measurement", "TestRecord", "compare_test"]


class Measurement(BaseModel):
    """One measured quantity, named by its design card key."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    quantity: str = Field(min_length=1)
    value: str = Field(min_length=1, description="value with unit, e.g. '1.83 kg/s'")
    uncertainty: str | None = Field(
        default=None, description="same unit dimension; None means unquantified"
    )
    method: str = Field(min_length=1, description="instrument or method")
    note: str = ""


class TestRecord(BaseModel):
    """A cold-flow or hot-fire test of hardware built from one design run (schema version 1)."""

    __test__ = False  # not a pytest test class
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"]
    test_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
    kind: Literal["cold_flow", "hot_fire"]
    date: dt.date
    facility: str = Field(min_length=1)
    hardware: str = Field(min_length=1, description="unit or serial tested")
    design_run: str = Field(min_length=1, description="name of the design run directory")
    operating_point: list[Measurement] = []
    measurements: list[Measurement] = Field(min_length=1)
    raw_data: list[str] = []
    notes: str = ""


@dataclass(frozen=True)
class HardwareComparison:
    measurements: list[dict[str, Any]]
    operating_point: list[dict[str, Any]]
    on_design_point: bool
    out_dir: Path


def _row(card: dict[str, Any], m: Measurement) -> dict[str, Any]:
    entry = card.get(m.quantity)
    if entry is None:
        raise MadPhyError(f"{m.quantity!r} is not on the design card")
    if isinstance(entry, NotComputed):
        raise MadPhyError(f"{m.quantity!r} was not computed by the design: {entry.reason}")
    assert isinstance(entry, Value)
    pred = entry.quantity
    if getattr(pred.magnitude, "ndim", 0):
        raise MadPhyError(f"{m.quantity!r} is a profile, not a single value")
    try:
        meas = Q_(m.value)
        unit = pred.units
        p, v = float(pred.m_as(unit)), float(meas.m_as(unit))
        u = None if m.uncertainty is None else abs(float(Q_(m.uncertainty).m_as(unit)))
    except (DimensionalityError, UndefinedUnitError, ValueError) as exc:
        raise MadPhyError(f"{m.quantity!r}: unit or dimension mismatch ({exc})") from exc
    return {
        "quantity": m.quantity,
        "unit": f"{unit:~}",
        "predicted": p,
        "measured": v,
        "uncertainty": u,
        "error_pct": None if v == 0 else 100.0 * (p / v - 1.0),
        "within_uncertainty": None if u is None else abs(p - v) <= u,
        "method": m.method,
    }


def compare_test(run_dir: str | Path, record_path: str | Path) -> HardwareComparison:
    """Compare a test record with its design run; write ``<run>/hardware/<test_id>/``."""
    rd = Path(run_dir)
    try:
        rec = TestRecord.model_validate_json(Path(record_path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise MadPhyError(f"cannot read test record {record_path}: {exc}") from exc
    if rec.design_run != rd.name:
        raise MadPhyError(
            f"record design_run {rec.design_run!r} is not this run ({rd.name!r}); compare it "
            "with the run the hardware was built from"
        )
    out = rd / "hardware" / rec.test_id
    if out.exists():
        raise MadPhyError(f"test {rec.test_id!r} was already compared ({out}); records are kept")
    design, _ = load_run_design(rd)
    rows = [_row(design.card, m) for m in rec.measurements]
    op = [_row(design.card, m) for m in rec.operating_point]
    on_point = all(r["within_uncertainty"] is not False for r in op)
    out.mkdir(parents=True)
    (out / "record.json").write_text(rec.model_dump_json(indent=2) + "\n", encoding="utf-8")
    payload = {
        "test_id": rec.test_id,
        "kind": rec.kind,
        "design_run": rd.name,
        "tier": design.tier_claim.value,
        "on_design_point": on_point,
        "operating_point": op,
        "measurements": rows,
    }
    (out / "comparison.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    (out / "comparison.md").write_text(_markdown(rec, rows, op, on_point), encoding="utf-8")
    return HardwareComparison(rows, op, on_point, out)


def _table(rows: list[dict[str, Any]]) -> list[str]:
    lines = [
        "| quantity | predicted | measured | uncertainty | unit | error % | within uncertainty |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        u = "unquantified" if r["uncertainty"] is None else f"{r['uncertainty']:.4g}"
        e = "n/a" if r["error_pct"] is None else f"{r['error_pct']:+.2f}"
        w = {None: "unquantified", True: "yes", False: "no"}[r["within_uncertainty"]]
        lines.append(
            f"| {r['quantity']} | {r['predicted']:.6g} | {r['measured']:.6g} | {u} | "
            f"{r['unit']} | {e} | {w} |"
        )
    return lines


def _markdown(
    rec: TestRecord, rows: list[dict[str, Any]], op: list[dict[str, Any]], on_point: bool
) -> str:
    head = [
        f"# Test {rec.test_id} ({rec.kind}) vs design run {rec.design_run}",
        "",
        f"{rec.date}, {rec.facility}, hardware {rec.hardware}. Error = predicted / measured - 1.",
        "",
    ]
    if not on_point:
        head += [
            "**OFF THE DESIGN POINT:** an operating-point value differs from the design by more "
            "than its uncertainty; the predictions below are for the design point, so this "
            "comparison is not like for like.",
            "",
        ]
    body = ["## Operating point", "", *(_table(op) if op else ["Not recorded."]), ""]
    body += ["## Measurements", "", *_table(rows), ""]
    return "\n".join(head + body)
