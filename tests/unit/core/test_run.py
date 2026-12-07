"""Tests for madphy.core.run and madphy.report.markdown."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from madphy.core.errors import RunError
from madphy.core.run import RUN_FILES, run_design, verify_run
from madphy.report.markdown import FORBIDDEN_CLAIMS, check_claim_wording

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
SPEC = FIXTURES / "toy_spec.json"
FAILING = FIXTURES / "toy_spec_failing.json"
NOW = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _toy(toy_registered: None) -> None:
    return None


def test_run_writes_all_files(tmp_path: Path) -> None:
    res = run_design(SPEC, tmp_path, now=NOW)
    assert res.run_dir.parent == tmp_path
    assert res.run_dir.name.startswith("20261207T120000Z_toy-demo_")
    for name in RUN_FILES:
        assert (res.run_dir / name).is_file(), name
    assert res.verification.passed


def test_run_dir_names_never_collide(tmp_path: Path) -> None:
    a = run_design(SPEC, tmp_path, now=NOW)
    b = run_design(SPEC, tmp_path, now=NOW)
    assert a.run_dir != b.run_dir


def test_manifest_contents(tmp_path: Path) -> None:
    res = run_design(SPEC, tmp_path, now=NOW)
    m = json.loads((res.run_dir / "manifest.json").read_text(encoding="utf-8"))
    for key in (
        "madphy_version",
        "python_version",
        "dependencies",
        "spec_hash",
        "files",
        "git_commit",
        "created_utc",
        "plugin",
    ):
        assert key in m, key
    assert {"pint", "pydantic", "numpy", "scipy"} <= set(m["dependencies"])
    assert set(m["files"]) == set(RUN_FILES) - {"manifest.json"}


def test_two_runs_have_identical_card_and_provenance(tmp_path: Path) -> None:
    a = run_design(SPEC, tmp_path / "a", now=NOW)
    b = run_design(SPEC, tmp_path / "b", now=datetime(2027, 1, 1, tzinfo=UTC))
    for name in ("design_card.json", "provenance.json", "verification.json", "spec.json"):
        assert (a.run_dir / name).read_bytes() == (b.run_dir / name).read_bytes(), name


def test_report_structure(tmp_path: Path) -> None:
    res = run_design(SPEC, tmp_path, now=NOW)
    text = (res.run_dir / "report.md").read_text(encoding="utf-8")
    assert "not safety certifications" in text
    assert "**Tier claimed:** none" in text
    idx = {
        h: text.index(h)
        for h in (
            "## Flags and failed checks",
            "## Spec",
            "## Design card",
            "## Not computed",
            "## Assumptions",
            "## Verification",
            "## Provenance",
            "## Environment",
        )
    }
    assert list(idx.values()) == sorted(idx.values()), "sections out of order"
    assert "DEFAULT_USED" in text  # height defaulted -> flagged
    assert "perimeter" in text  # not-computed entry listed
    assert "| `width` | 2 m |" in text  # quantities rendered with units, not as dicts
    assert "madphy-test-fixture" in text or "MadPhy test suite" in text
    check_claim_wording(text)


def test_failing_run_still_writes_and_reports_failure_first(tmp_path: Path) -> None:
    res = run_design(FAILING, tmp_path, now=NOW)
    assert not res.verification.passed
    text = (res.run_dir / "report.md").read_text(encoding="utf-8")
    flags_at = text.index("## Flags and failed checks")
    assert text.index("toy.area_below_max") > flags_at
    assert text.index("toy.area_below_max") < text.index("## Spec")
    assert "FAILED" in text


@pytest.mark.parametrize("bad", ["Matches Noyron output", "This design is validated."])
def test_forbidden_wording_guard(bad: str) -> None:
    with pytest.raises(RunError, match="claim"):
        check_claim_wording(bad)
    assert FORBIDDEN_CLAIMS


def test_guard_allows_neutral_wording() -> None:
    check_claim_wording("model validation checks: none yet; hardware validation: Phase 8")


def test_verify_untouched_run(tmp_path: Path) -> None:
    res = run_design(SPEC, tmp_path, now=NOW)
    v = verify_run(res.run_dir)
    assert v.reproducible, v.differences
    assert v.verification.passed


def test_verify_detects_tampering(tmp_path: Path) -> None:
    res = run_design(SPEC, tmp_path, now=NOW)
    card = res.run_dir / "design_card.json"
    card.write_text(
        card.read_text(encoding="utf-8").replace('"value": 2.0', '"value": 3.0'), encoding="utf-8"
    )
    v = verify_run(res.run_dir)
    assert not v.reproducible
    assert any("design_card.json" in d for d in v.differences)


def test_verify_missing_run_dir(tmp_path: Path) -> None:
    with pytest.raises(RunError, match="not found"):
        verify_run(tmp_path / "nope")
