"""Tests for the madphy CLI (typer)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from madphy.cli import EXIT_CHECKS_FAILED, EXIT_INPUT_ERROR, EXIT_NOT_REPRODUCIBLE, app

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
runner = CliRunner()


@pytest.fixture(autouse=True)
def _toy(toy_registered: None) -> None:
    return None


def _run_dirs(root: Path) -> list[Path]:
    return [p for p in root.iterdir() if p.is_dir()]


def test_design_success(tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["design", str(FIXTURES / "toy_spec.json"), "--runs-dir", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    (run_dir,) = _run_dirs(tmp_path)
    assert str(run_dir.name) in result.output
    assert "PASSED" in result.output


def test_design_bad_spec_names_field(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    data = json.loads((FIXTURES / "toy_spec.json").read_text(encoding="utf-8"))
    data["width"] = 2
    bad.write_text(json.dumps(data), encoding="utf-8")
    result = runner.invoke(app, ["design", str(bad), "--runs-dir", str(tmp_path / "runs")])
    assert result.exit_code == EXIT_INPUT_ERROR
    assert "width" in result.output
    assert not (tmp_path / "runs").exists()


def test_design_failing_checks_exit_nonzero_but_write_run(tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["design", str(FIXTURES / "toy_spec_failing.json"), "--runs-dir", str(tmp_path)]
    )
    assert result.exit_code == EXIT_CHECKS_FAILED
    assert "toy.area_below_max" in result.output
    assert len(_run_dirs(tmp_path)) == 1


def test_verify_untouched_run(tmp_path: Path) -> None:
    runner.invoke(app, ["design", str(FIXTURES / "toy_spec.json"), "--runs-dir", str(tmp_path)])
    (run_dir,) = _run_dirs(tmp_path)
    result = runner.invoke(app, ["verify", str(run_dir)])
    assert result.exit_code == 0, result.output
    assert "reproducible" in result.output


def test_verify_tampered_run(tmp_path: Path) -> None:
    runner.invoke(app, ["design", str(FIXTURES / "toy_spec.json"), "--runs-dir", str(tmp_path)])
    (run_dir,) = _run_dirs(tmp_path)
    (run_dir / "provenance.json").write_text("{}", encoding="utf-8")
    result = runner.invoke(app, ["verify", str(run_dir)])
    assert result.exit_code == EXIT_NOT_REPRODUCIBLE
    assert "provenance.json" in result.output


def test_verify_missing_dir(tmp_path: Path) -> None:
    result = runner.invoke(app, ["verify", str(tmp_path / "nope")])
    assert result.exit_code == EXIT_INPUT_ERROR


def test_plugins_lists_models_with_fidelity_and_citations() -> None:
    result = runner.invoke(app, ["plugins"])
    assert result.exit_code == 0, result.output
    assert "toy" in result.output
    assert "L0" in result.output
    assert "MadPhy test suite" in result.output
