"""AM rules file and the domain-agnostic manufacturing checks (principles §8)."""

from __future__ import annotations

from typing import Any

import pytest

from madphy.core.verification import Severity
from madphy.manufacturing import (
    Features,
    ManufacturingError,
    list_rules,
    load_rules,
    manufacturing_checks,
)


def test_lpbf_rules_load_with_citation_and_gaps() -> None:
    r = load_rules("lpbf_gradl2022")
    assert r.min_feature.m_as("mm") == pytest.approx(0.2)
    assert r.material_basis == "Inconel 718"
    assert r.citation.doi == "10.1007/s11665-022-06850-0" and "4.1.2" in (r.citation.locator or "")
    assert set(r.not_specified) >= {"overhang angle", "build volume"}


def test_unknown_rules_name_is_refused() -> None:
    with pytest.raises(ManufacturingError, match="unknown"):
        load_rules("../lpbf_gradl2022")


def _run(features: Features | None) -> dict[str, Any]:
    checks = manufacturing_checks(load_rules("lpbf_gradl2022"), lambda _d: features, "p")
    return {c.id: (c.severity, c.fn(None)) for c in checks}  # type: ignore[arg-type]


def _f(size: float, links: list[tuple[str, str]]) -> Features:
    return Features(sizes={"liner": 1.0, "rib": size}, passages={"a", "b", "c"}, links=links)


@pytest.mark.parametrize(("size", "ok"), [(0.19, False), (0.2, True)])
def test_min_feature(size: float, ok: bool) -> None:
    sev, out = _run(_f(size, [("outside", "a"), ("a", "b"), ("b", "c")]))["p.am_min_feature"]
    assert sev == Severity.ERROR and out.passed is ok
    assert "rib" in out.message and "Inconel 718" in out.message


def test_enclosed_passage_fails() -> None:
    res = _run(_f(1.0, [("outside", "a"), ("b", "c")]))
    sev, out = res["p.am_powder_removal"]
    assert sev == Severity.ERROR and out.passed is False and "b" in out.message
    linked = _run(_f(1.0, [("outside", "a"), ("a", "c"), ("c", "b")]))
    assert linked["p.am_powder_removal"][1].passed is True


def test_unspecified_rules_warn_and_nothing_applies_without_features() -> None:
    res = _run(_f(1.0, [("outside", "a"), ("a", "b"), ("b", "c")]))
    sev, out = res["p.am_overhang_angle"]
    assert sev == Severity.WARNING and out.passed is False and "not checked" in out.message
    assert all(o.passed is None for _, o in _run(None).values())


def test_rules_files_are_listed() -> None:
    assert "lpbf_gradl2022" in list_rules()
