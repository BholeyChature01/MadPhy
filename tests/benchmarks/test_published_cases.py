"""Run every published-case benchmark file (plugins/rocket_engine/benchmarks/*/*.json)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from madphy.core.provenance import Value
from rocket_engine.benchmarks import BenchmarkCase, load_cases
from rocket_engine.plugin import PLUGIN
from rocket_engine.spec import RocketEngineSpec

pytestmark = pytest.mark.benchmark

CASES = load_cases()
ACTIVE = [(p, c) for p, c in CASES if c.status == "active"]


@pytest.mark.parametrize("nozzle_type", ["bell", "annular_aerospike"])
def test_gate_status(nozzle_type: str) -> None:
    if not any(c.nozzle_type == nozzle_type for _, c in ACTIVE):
        pytest.skip(f"no published {nozzle_type} case yet: Phase 2 gate open for {nozzle_type}")


@pytest.mark.parametrize(("path", "case"), ACTIVE, ids=[c.id for _, c in ACTIVE])
def test_published_case(path: Path, case: BenchmarkCase) -> None:
    design = PLUGIN.design(RocketEngineSpec.model_validate(case.spec))
    for key, exp in case.expected.items():
        entry = design.card[key]
        assert isinstance(entry, Value), f"{key} not computed"
        got = entry.quantity.m_as(exp.unit)
        assert got == pytest.approx(exp.value, rel=exp.rel_tol), (
            f"{case.id} {key}: {got} vs published {exp.value} {exp.unit} ({exp.source_locator})"
        )


def test_case_files_must_cite_and_sit_in_their_folder(tmp_path: Path) -> None:
    (tmp_path / "bell").mkdir()
    bad = {
        "id": "x",
        "nozzle_type": "annular_aerospike",
        "status": "pending",
        "spec": {},
        "expected": {},
        "citation": {"key": "k", "authors": "a", "title": "t", "year": 2000},
    }
    (tmp_path / "bell" / "x.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="wrong folder"):
        load_cases(tmp_path)
    del bad["citation"]
    (tmp_path / "bell" / "x.json").write_text(json.dumps({**bad, "nozzle_type": "bell"}))
    with pytest.raises(ValueError):
        load_cases(tmp_path)
