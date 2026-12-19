"""Printability review package for a run directory (Phase 6 gate support)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from madphy.cli import app
from madphy.core.errors import MadPhyError
from madphy.report.review_package import QUESTIONS, write_review_package


def _result(check_id: str, status: str, message: str) -> dict[str, object]:
    return {"check_id": check_id, "status": status, "message": message, "severity": "error"}


def _run(tmp_path: Path, *, passed: bool = True, geometry: bool = True) -> Path:
    run = tmp_path / "20261209T000000Z_test-engine_abc"
    run.mkdir()
    results = [
        _result("x.hot_wall", "pass", "ok"),
        _result("x.am_overhang_angle", "warn", "overhang angle not checked: no cited value"),
    ]
    if not passed:
        results.append(_result("x.liner_stress", "fail", "liner ratio 1.2"))
    (run / "verification.json").write_text(json.dumps({"passed": passed, "results": results}))
    (run / "design_card.json").write_text("{}")
    (run / "report.md").write_text("# report\n")
    if geometry:
        stamp = run / "geometry" / "20261209-000000" / "cadquery"
        stamp.mkdir(parents=True)
        (stamp / "part.step").write_text("step")
        (stamp / "part.stl").write_text("stl")
    return run


def test_package_copies_files_and_lists_warnings_and_questions(tmp_path: Path) -> None:
    out = write_review_package(_run(tmp_path))
    assert out == tmp_path / "20261209T000000Z_test-engine_abc" / "review"
    for name in ("design_card.json", "verification.json", "report.md"):
        assert (out / name).is_file()
    assert (out / "geometry" / "20261209-000000" / "cadquery" / "part.step").is_file()
    text = (out / "REVIEW.md").read_text(encoding="utf-8")
    assert text.startswith("Design checks: PASSED")
    assert "x.am_overhang_angle" in text and "overhang angle not checked" in text
    assert all(q in text for q in QUESTIONS)
    assert "not a safety certification" in text and "export" in text


def test_failed_checks_lead_the_review(tmp_path: Path) -> None:
    text = (write_review_package(_run(tmp_path, passed=False)) / "REVIEW.md").read_text("utf-8")
    assert text.startswith("CHECKS FAILED")
    assert "x.liner_stress" in text and "liner ratio 1.2" in text


def test_run_without_geometry_says_so(tmp_path: Path) -> None:
    text = (write_review_package(_run(tmp_path, geometry=False)) / "REVIEW.md").read_text("utf-8")
    assert "no STEP/STL found" in text


def test_not_a_run_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(MadPhyError, match="not a run directory"):
        write_review_package(tmp_path)


def test_cli_writes_the_package(tmp_path: Path) -> None:
    res = CliRunner().invoke(app, ["review-package", str(_run(tmp_path))])
    assert res.exit_code == 0, res.output
    assert "REVIEW.md" in res.output
