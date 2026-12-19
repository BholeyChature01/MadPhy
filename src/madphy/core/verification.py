"""Verification engine: a registry of checks run automatically on every design (principles §9).

Check categories stay separate in reports. Runtime design checks (sanity bounds, margins,
consistency) are different from model validation against published data and from hardware
validation. The engine never swallows an exception from a check: a check that crashes is
recorded with status ``ERROR`` and fails the run.
"""

from __future__ import annotations

import traceback
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict

from madphy.core.design import Design
from madphy.core.errors import VerificationError
from madphy.core.provenance import Citation, NotComputed, Value
from madphy.core.units import Quantity, QuantityAnnotation, is_array

__all__ = [
    "Check",
    "CheckCategory",
    "CheckRegistry",
    "CheckResult",
    "CheckStatus",
    "Outcome",
    "Severity",
    "VerificationReport",
    "bounds_check",
    "margin_check",
    "run_checks",
]

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class CheckCategory(StrEnum):
    SANITY = "sanity"
    MARGIN = "margin"
    CONSISTENCY = "consistency"
    MODEL_VALIDATION = "model_validation"
    HARDWARE_VALIDATION = "hardware_validation"


class Severity(StrEnum):
    ERROR = "error"
    """A failure fails the run."""
    WARNING = "warning"
    """A failure is reported prominently but does not fail the run."""


class CheckStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    WARN = "warn"
    NOT_APPLICABLE = "not_applicable"
    ERROR = "error"


class Outcome(BaseModel):
    """What a check function returns. ``passed=None`` means not applicable."""

    model_config = _FROZEN

    passed: bool | None
    message: str
    measured: Annotated[Quantity, QuantityAnnotation()] | None = None
    limit: str | None = None
    margin: float | None = None


class CheckResult(BaseModel):
    model_config = _FROZEN

    check_id: str
    description: str
    category: CheckCategory
    severity: Severity
    status: CheckStatus
    message: str
    measured: Annotated[Quantity, QuantityAnnotation()] | None = None
    limit: str | None = None
    margin: float | None = None
    citations: tuple[Citation, ...] = ()
    detail: str | None = None


CheckFn = Callable[[Design], Outcome]


@dataclass(frozen=True)
class Check:
    id: str
    description: str
    category: CheckCategory
    severity: Severity
    fn: CheckFn
    citations: tuple[Citation, ...] = field(default=())


class CheckRegistry:
    """Ordered collection of checks with unique ids."""

    def __init__(self, checks: Iterable[Check] = ()) -> None:
        self._checks: dict[str, Check] = {}
        for c in checks:
            self.add(c)

    def add(self, check: Check) -> Check:
        if check.id in self._checks:
            raise VerificationError(f"duplicate check id {check.id!r}")
        self._checks[check.id] = check
        return check

    def check(
        self,
        *,
        id: str,
        description: str,
        category: CheckCategory,
        severity: Severity = Severity.ERROR,
        citations: Sequence[Citation] = (),
    ) -> Callable[[CheckFn], CheckFn]:
        """Decorator form of :meth:`add`."""

        def decorate(fn: CheckFn) -> CheckFn:
            self.add(Check(id, description, category, severity, fn, tuple(citations)))
            return fn

        return decorate

    def __iter__(self) -> Iterator[Check]:
        return iter(self._checks.values())

    def __len__(self) -> int:
        return len(self._checks)

    def ids(self) -> list[str]:
        return list(self._checks)


class VerificationReport(BaseModel):
    model_config = _FROZEN

    results: tuple[CheckResult, ...]

    @property
    def passed(self) -> bool:
        return not self.failures()

    def failures(self) -> list[CheckResult]:
        """Results that fail the run: ERROR-severity FAILs and crashed checks."""
        return [r for r in self.results if r.status in (CheckStatus.FAIL, CheckStatus.ERROR)]

    def warnings(self) -> list[CheckResult]:
        return [r for r in self.results if r.status is CheckStatus.WARN]

    def by_category(self) -> dict[CheckCategory, list[CheckResult]]:
        out: dict[CheckCategory, list[CheckResult]] = {}
        for r in self.results:
            out.setdefault(r.category, []).append(r)
        return out


def _status(outcome: Outcome, severity: Severity) -> CheckStatus:
    if outcome.passed is None:
        return CheckStatus.NOT_APPLICABLE
    if outcome.passed:
        return CheckStatus.PASS
    return CheckStatus.FAIL if severity is Severity.ERROR else CheckStatus.WARN


def run_checks(design: Design, registry: CheckRegistry) -> VerificationReport:
    """Run every check. Exceptions inside checks become ``ERROR`` results, never silence."""
    results: list[CheckResult] = []
    for c in registry:
        try:
            outcome = c.fn(design)
            if not isinstance(outcome, Outcome):
                raise TypeError(f"check returned {type(outcome).__name__}, expected Outcome")
        except Exception as exc:
            outcome = None
            crash = f"check crashed: {type(exc).__name__}: {exc}"
            detail = traceback.format_exc()
        results.append(
            CheckResult(
                check_id=c.id,
                description=c.description,
                category=c.category,
                severity=c.severity,
                citations=c.citations,
                status=CheckStatus.ERROR if outcome is None else _status(outcome, c.severity),
                message=crash if outcome is None else outcome.message,
                measured=None if outcome is None else outcome.measured,
                limit=None if outcome is None else outcome.limit,
                margin=None if outcome is None else outcome.margin,
                detail=detail if outcome is None else None,
            )
        )
    return VerificationReport(results=tuple(results))


def _card_value(design: Design, key: str) -> Value | NotComputed:
    if key not in design.card:
        raise KeyError(f"design card has no entry {key!r}")
    return design.card[key]


def _scalar_value(design: Design, key: str) -> Value | NotComputed:
    entry = _card_value(design, key)
    if isinstance(entry, Value) and is_array(entry.quantity):
        raise VerificationError(f"{key} is list-valued; bounds/margin checks need one value")
    return entry


def bounds_check(
    *,
    id: str,
    value_key: str,
    lo: Quantity | None,
    hi: Quantity | None,
    citations: Sequence[Citation],
    description: str | None = None,
    category: CheckCategory = CheckCategory.SANITY,
    severity: Severity = Severity.ERROR,
) -> Check:
    """Check that a card value lies in [lo, hi]. The bounds must be cited (principles §9)."""
    if not citations:
        raise VerificationError(f"bounds check {id!r} needs a citation for its bounds")
    if lo is None and hi is None:
        raise VerificationError(f"bounds check {id!r} needs at least one bound")
    lo_s = f"{lo:~P}" if lo is not None else "-inf"
    hi_s = f"{hi:~P}" if hi is not None else "+inf"
    limit = f"[{lo_s}, {hi_s}]"

    def fn(design: Design) -> Outcome:
        entry = _scalar_value(design, value_key)
        if isinstance(entry, NotComputed):
            return Outcome(passed=None, message=f"{value_key} not computed: {entry.reason}")
        q = entry.quantity
        ok = (lo is None or q >= lo) and (hi is None or q <= hi)
        verdict = "within" if ok else "OUTSIDE"
        return Outcome(
            passed=bool(ok),
            message=f"{value_key} = {q:~P} {verdict} {limit}",
            measured=q,
            limit=limit,
        )

    return Check(
        id,
        description or f"{value_key} within physically possible bounds {limit}",
        category,
        severity,
        fn,
        tuple(citations),
    )


def margin_check(
    *,
    id: str,
    value_key: str,
    limit: Quantity | str,
    kind: Literal["max", "min"],
    required_margin: float = 0.0,
    description: str | None = None,
    citations: Sequence[Citation] = (),
    severity: Severity = Severity.ERROR,
) -> Check:
    """Check a card value against a limit with a required fractional margin.

    ``kind="max"``: margin = (limit - value) / limit (the value must stay below the limit).
    ``kind="min"``: margin = (value - limit) / limit (the value must stay above the limit).
    ``limit`` is a Quantity or the key of another card entry. Passes if
    margin >= ``required_margin``.
    """

    def fn(design: Design) -> Outcome:
        entry = _scalar_value(design, value_key)
        if isinstance(entry, NotComputed):
            return Outcome(passed=None, message=f"{value_key} not computed: {entry.reason}")
        if isinstance(limit, str):
            lim_entry = _scalar_value(design, limit)
            if isinstance(lim_entry, NotComputed):
                return Outcome(passed=None, message=f"limit {limit} not computed")
            lim = lim_entry.quantity
        else:
            lim = limit
        q = entry.quantity.to(lim.units)
        diff: Quantity = (lim - q) if kind == "max" else (q - lim)
        margin = float((diff / lim).to("dimensionless").magnitude)
        ok = margin >= required_margin
        return Outcome(
            passed=ok,
            message=(
                f"{value_key} = {q:~P} vs {kind} limit {lim:~P}: margin {margin:.3%} "
                f"(required >= {required_margin:.3%})"
            ),
            measured=entry.quantity,
            limit=f"{kind} {lim:~P}",
            margin=margin,
        )

    lim_text = limit if isinstance(limit, str) else f"{limit:~P}"
    return Check(
        id,
        description or f"{value_key} {kind} limit {lim_text}",
        CheckCategory.MARGIN,
        severity,
        fn,
        tuple(citations),
    )
