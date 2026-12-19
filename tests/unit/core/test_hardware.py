"""Phase 8: hardware test records (schema) and their comparison with a design run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from madphy.cli import app
from madphy.core.errors import MadPhyError
from madphy.core.run import run_design
from madphy.validation.hardware import TestRecord, compare_test

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.fixture(autouse=True)
def _toy(toy_registered: None) -> None:
    return None


@pytest.fixture
def run(tmp_path: Path) -> Path:
    return run_design(FIXTURES / "toy_spec.json", tmp_path / "runs").run_dir


def _record(run: Path, **over: Any) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "schema_version": "1",
        "test_id": "cf-001",
        "kind": "cold_flow",
        "date": "2026-12-09",
        "facility": "test stand A",
        "hardware": "unit 1",
        "design_run": run.name,
        "operating_point": [
            {"quantity": "width", "value": "2.0 m", "uncertainty": "0.01 m", "method": "caliper"}
        ],
        "measurements": [
            {"quantity": "area", "value": "2.1 m**2", "uncertainty": "0.05 m**2", "method": "scan"}
        ],
    }
    rec.update(over)
    return rec


def _write(tmp_path: Path, rec: dict[str, Any]) -> Path:
    p = tmp_path / "record.json"
    p.write_text(json.dumps(rec), encoding="utf-8")
    return p


@pytest.mark.parametrize(
    "over",
    [
        {"kind": "static_fire"},
        {"test_id": "../x"},
        {"measurements": []},
        {"extra_field": 1},
    ],
)
def test_record_schema_rejects_bad_records(run: Path, over: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        TestRecord.model_validate(_record(run, **over))


def test_comparison_reports_error_and_uncertainty(run: Path, tmp_path: Path) -> None:
    res = compare_test(run, _write(tmp_path, _record(run)))
    row = res.measurements[0]
    assert row["predicted"] == pytest.approx(2.0)
    assert row["measured"] == pytest.approx(2.1)
    assert row["error_pct"] == pytest.approx((2.0 / 2.1 - 1) * 100)
    assert row["within_uncertainty"] is False
    assert res.on_design_point is True
    out = run / "hardware" / "cf-001"
    for name in ("record.json", "comparison.json", "comparison.md"):
        assert (out / name).is_file()


def test_unquantified_uncertainty_is_said_so(run: Path, tmp_path: Path) -> None:
    rec = _record(run)
    del rec["measurements"][0]["uncertainty"]
    row = compare_test(run, _write(tmp_path, rec)).measurements[0]
    assert row["within_uncertainty"] is None
    assert "unquantified" in (run / "hardware" / "cf-001" / "comparison.md").read_text()


def test_off_design_operating_point_is_flagged(run: Path, tmp_path: Path) -> None:
    rec = _record(run)
    rec["operating_point"][0]["value"] = "2.5 m"
    res = compare_test(run, _write(tmp_path, rec))
    assert res.on_design_point is False
    assert "OFF THE DESIGN POINT" in (run / "hardware" / "cf-001" / "comparison.md").read_text()


@pytest.mark.parametrize(
    ("change", "match"),
    [
        ({"quantity": "volume"}, "not on the design card"),
        ({"quantity": "perimeter"}, "not computed"),
        ({"value": "2 kg"}, "dimension"),
    ],
)
def test_bad_measurements_fail_loudly(
    run: Path, tmp_path: Path, change: dict[str, str], match: str
) -> None:
    rec = _record(run)
    rec["measurements"][0].update(change)
    with pytest.raises(MadPhyError, match=match):
        compare_test(run, _write(tmp_path, rec))


def test_record_for_another_run_is_refused(run: Path, tmp_path: Path) -> None:
    with pytest.raises(MadPhyError, match="design_run"):
        compare_test(run, _write(tmp_path, _record(run, design_run="other")))


def test_a_compared_test_is_not_overwritten(run: Path, tmp_path: Path) -> None:
    p = _write(tmp_path, _record(run))
    compare_test(run, p)
    with pytest.raises(MadPhyError, match="already"):
        compare_test(run, p)


def test_cli_hardware_compare(run: Path, tmp_path: Path) -> None:
    p = _write(tmp_path, _record(run))
    res = CliRunner().invoke(app, ["hardware", "compare", str(run), str(p)])
    assert res.exit_code == 0, res.output
    assert "area" in res.output and "-4.76" in res.output
