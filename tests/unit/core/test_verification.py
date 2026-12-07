"""Tests for madphy.core.verification."""

from __future__ import annotations

import pytest

from madphy.core.design import Design
from madphy.core.errors import VerificationError
from madphy.core.units import Q_
from madphy.core.verification import (
    Check,
    CheckCategory,
    CheckRegistry,
    CheckStatus,
    Outcome,
    Severity,
    bounds_check,
    margin_check,
    run_checks,
)
from tests.fixtures.toy_plugin import PLUGIN, TOY_CITATION, ToySpec


def _design(width: str = "2 m", max_area: str = "10 m**2") -> Design:
    spec = ToySpec.model_validate(
        {"schema_version": "1", "domain": "toy", "name": "t", "width": width, "max_area": max_area}
    )
    return PLUGIN.design(spec)


def _const(passed: bool | None) -> Check:
    return Check(
        id=f"c{passed}",
        description="constant",
        category=CheckCategory.CONSISTENCY,
        severity=Severity.ERROR,
        fn=lambda d: Outcome(passed=passed, message="x"),
    )


def test_duplicate_id_rejected() -> None:
    reg = CheckRegistry([_const(True)])
    with pytest.raises(VerificationError, match="duplicate"):
        reg.add(_const(True))


def test_decorator_registration() -> None:
    reg = CheckRegistry()

    @reg.check(id="x", description="d", category=CheckCategory.SANITY)
    def _x(d: Design) -> Outcome:
        return Outcome(passed=True, message="ok")

    assert reg.ids() == ["x"]


def test_crashing_check_is_error_and_fails_report() -> None:
    def boom(d: Design) -> Outcome:
        raise RuntimeError("kaboom")

    reg = CheckRegistry([Check("boom", "d", CheckCategory.SANITY, Severity.WARNING, boom)])
    rep = run_checks(_design(), reg)
    (r,) = rep.results
    assert r.status is CheckStatus.ERROR
    assert "kaboom" in r.message and r.detail and "RuntimeError" in r.detail
    assert not rep.passed


def test_check_returning_wrong_type_is_error() -> None:
    reg = CheckRegistry(
        [Check("bad", "d", CheckCategory.SANITY, Severity.ERROR, lambda d: True)]  # type: ignore[arg-type,return-value]
    )
    assert run_checks(_design(), reg).results[0].status is CheckStatus.ERROR


def test_passed_logic() -> None:
    assert run_checks(_design(), CheckRegistry([_const(True), _const(None)])).passed
    assert not run_checks(_design(), CheckRegistry([_const(False)])).passed
    warn = Check(
        "w",
        "d",
        CheckCategory.SANITY,
        Severity.WARNING,
        lambda d: Outcome(passed=False, message="meh"),
    )
    rep = run_checks(_design(), CheckRegistry([warn]))
    assert rep.passed and rep.results[0].status is CheckStatus.WARN
    assert rep.warnings()


def test_categories_kept_separate() -> None:
    reg = CheckRegistry(
        [
            _const(True),
            Check(
                "s",
                "d",
                CheckCategory.SANITY,
                Severity.ERROR,
                lambda d: Outcome(passed=True, message=""),
            ),
        ]
    )
    cats = run_checks(_design(), reg).by_category()
    assert set(cats) == {CheckCategory.CONSISTENCY, CheckCategory.SANITY}


def test_bounds_check_requires_citation() -> None:
    with pytest.raises(VerificationError, match="citation"):
        bounds_check(id="b", value_key="area", lo=Q_(0, "m**2"), hi=None, citations=())


def test_bounds_check_pass_fail_and_not_computed() -> None:
    d = _design()
    ok = bounds_check(
        id="a", value_key="area", lo=Q_(1, "m**2"), hi=Q_(3, "m**2"), citations=(TOY_CITATION,)
    )
    bad = bounds_check(
        id="b", value_key="area", lo=Q_(5, "m**2"), hi=None, citations=(TOY_CITATION,)
    )
    nc = bounds_check(
        id="c", value_key="perimeter", lo=Q_(0, "m"), hi=None, citations=(TOY_CITATION,)
    )
    missing = bounds_check(
        id="d", value_key="nope", lo=Q_(0, "m"), hi=None, citations=(TOY_CITATION,)
    )
    res = {
        r.check_id: r.status for r in run_checks(d, CheckRegistry([ok, bad, nc, missing])).results
    }
    assert res == {
        "a": CheckStatus.PASS,
        "b": CheckStatus.FAIL,
        "c": CheckStatus.NOT_APPLICABLE,
        "d": CheckStatus.ERROR,
    }


def test_margin_check_max_and_min() -> None:
    d = _design()  # area = 2 m^2, max_area = 10 m^2
    mx = margin_check(id="mx", value_key="area", limit="max_area", kind="max", required_margin=0.5)
    mn = margin_check(id="mn", value_key="area", limit=Q_(1.0, "m**2"), kind="min")
    tight = margin_check(
        id="t", value_key="area", limit="max_area", kind="max", required_margin=0.9
    )
    results = {r.check_id: r for r in run_checks(d, CheckRegistry([mx, mn, tight])).results}
    assert results["mx"].status is CheckStatus.PASS
    assert results["mx"].margin == pytest.approx(0.8)
    assert results["mn"].margin == pytest.approx(1.0)
    assert results["t"].status is CheckStatus.FAIL


def test_toy_plugin_checks_fail_when_area_exceeds_limit() -> None:
    d = _design(width="20 m", max_area="10 m**2")
    rep = run_checks(d, PLUGIN.checks())
    assert not rep.passed
    assert [r.check_id for r in rep.failures()] == ["toy.area_below_max"]
