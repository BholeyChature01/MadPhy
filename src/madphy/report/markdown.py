"""Human-readable Markdown report for a design run.

Order (CLAUDE.md §15 "Flag, don't hide"): safety notice, summary with the tier claim, then
flags and failed checks *before* anything else, then spec, design card, not-computed list,
assumptions, verification by category, provenance appendix and environment.

:func:`check_claim_wording` refuses to emit "Noyron" or "validated" because no tier is
claimed (CLAUDE.md §2, §15 "Honest labels").
"""

from __future__ import annotations

import re
from typing import Any

from madphy.core.design import TIER_GATES, Design
from madphy.core.errors import RunError
from madphy.core.provenance import NotComputed, Value
from madphy.core.units import is_array, quantity_from_dict
from madphy.core.verification import CheckCategory, CheckStatus, VerificationReport

__all__ = ["FORBIDDEN_CLAIMS", "SAFETY_NOTICE", "check_claim_wording", "render_report"]

SAFETY_NOTICE = (
    "> **Safety notice.** Software outputs are design aids, not safety certifications. "
    "Nothing in this report is approved for flight or testing. Cold-flow and hot-fire tests "
    "happen only with proper facilities, trained supervision, pressure-rated hardware and "
    "approvals under local law and institutional rules. Propulsion designs may be subject to "
    "export control; check before sharing."
)

FORBIDDEN_CLAIMS: dict[str, re.Pattern[str]] = {
    "Noyron comparison (requires T3 evidence)": re.compile(r"noyron", re.IGNORECASE),
    "'validated' (requires T3 evidence)": re.compile(r"\bvalidated\b", re.IGNORECASE),
}

_CATEGORY_TITLES = {
    CheckCategory.SANITY: "Sanity bounds",
    CheckCategory.MARGIN: "Margins",
    CheckCategory.CONSISTENCY: "Consistency",
    CheckCategory.MODEL_VALIDATION: "Model validation (against published data)",
    CheckCategory.HARDWARE_VALIDATION: "Hardware validation (against test data)",
}


def check_claim_wording(text: str) -> None:
    """Raise RunError if ``text`` contains claim wording that no tier evidence supports."""
    for label, pattern in FORBIDDEN_CLAIMS.items():
        if m := pattern.search(text):
            line = text[: m.start()].count("\n") + 1
            raise RunError(f"report would contain an unsupported claim: {label} (line {line})")


def _cell(text: object) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _fmt(value: Value) -> str:
    q = value.quantity
    if is_array(q):  # full list stays in design.json; the report shows a summary
        lo, hi = q.min(), q.max()
        return f"{q.magnitude.size} points, {lo.magnitude:.6g} to {hi.magnitude:.6g} {q.units:~P}"
    return format(q, ".6g~P")


def _spec_value(val: object) -> object:
    if isinstance(val, dict):
        if set(val) == {"value", "unit"}:
            return format(quantity_from_dict(val), ".6g~P")
        return {k: _spec_value(v) for k, v in val.items()}
    return val


def _flags_section(design: Design, report: VerificationReport) -> list[str]:
    lines = ["## Flags and failed checks", ""]
    failures = report.failures()
    warnings = report.warnings()
    flags = design.all_flags()
    if not (failures or warnings or flags):
        return [*lines, "None.", ""]
    for r in failures:
        lines.append(f"- **{r.status.value.upper()}** `{r.check_id}`: {r.message}")
    for r in warnings:
        lines.append(f"- **WARN** `{r.check_id}`: {r.message}")
    for f in flags:
        subject = f" ({f.subject})" if f.subject else ""
        lines.append(f"- {f.severity.value.upper()} `{f.code}`{subject}: {f.message}")
    return [*lines, ""]


def _spec_section(design: Design) -> list[str]:
    lines = ["## Spec", "", "| Field | Value |", "|---|---|"]
    for key, val in design.spec.model_dump(mode="json").items():
        lines.append(f"| `{key}` | {_cell(_spec_value(val))} |")
    defaults = design.spec.defaults_used()
    lines += ["", "Defaults used: " + (", ".join(f"`{d}`" for d in defaults) or "none"), ""]
    return lines


def _card_section(design: Design) -> list[str]:
    lines = [
        "## Design card",
        "",
        "| Entry | Value | Fidelity | Source | Uncertainty | Flags |",
        "|---|---|---|---|---|---|",
    ]
    for key, entry in design.card.items():
        if isinstance(entry, NotComputed):
            lines.append(f"| `{key}` | not computed | | | | |")
            continue
        p = entry.provenance
        fid = p.fidelity.value if p.fidelity else "n/a (input)"
        flags = ", ".join(f.code for f in p.flags)
        lines.append(
            f"| `{key}` | {_cell(_fmt(entry))} | {fid} | {_cell(p.source.name)} "
            f"({p.source.kind.value}) | {_cell(p.uncertainty.describe())} | {flags} |"
        )
    return [*lines, ""]


def _not_computed_section(design: Design) -> list[str]:
    lines = ["## Not computed", ""]
    entries = [(k, e) for k, e in design.card.items() if isinstance(e, NotComputed)]
    if not entries:
        return [*lines, "None.", ""]
    for key, e in entries:
        missing = f" (missing: {', '.join(e.missing)})" if e.missing else ""
        lines.append(f"- `{key}`: {e.reason}{missing}")
    return [*lines, ""]


def _assumptions_section(design: Design) -> list[str]:
    lines = ["## Assumptions", ""]
    seen: list[str] = []
    for a in design.assumptions:
        if a not in seen:
            seen.append(a)
    by_text: dict[str, list[str]] = {}  # one line per assumption, listing every model using it
    for v in design.graph.values():
        for a in v.provenance.assumptions:
            models = by_text.setdefault(a, [])
            if v.provenance.source.name not in models:
                models.append(v.provenance.source.name)
    for a, models in by_text.items():
        label = "model" if len(models) == 1 else "models"
        seen.append(f"{a} ({label} {', '.join(f'`{m}`' for m in models)})")
    return [*lines, *(f"- {a}" for a in seen), ""] if seen else [*lines, "None stated.", ""]


def _verification_section(report: VerificationReport) -> list[str]:
    verdict = "PASSED" if report.passed else f"FAILED ({len(report.failures())} failing)"
    lines = [
        "## Verification",
        "",
        f"**Design checks:** {verdict}.",
        "",
        "The three verification layers are tracked separately (CLAUDE.md §9). Code "
        "verification is the unit-test suite (`uv run pytest`) and is not part of a design "
        "run. Model validation and hardware validation results appear below only if checks "
        "of those categories exist.",
        "",
    ]
    by_cat = report.by_category()
    for cat in CheckCategory:
        lines.append(f"### {_CATEGORY_TITLES[cat]}")
        lines.append("")
        results = by_cat.get(cat, [])
        if not results:
            lines += ["No checks in this category.", ""]
            continue
        lines += ["| Check | Status | Result | Limit | Margin |", "|---|---|---|---|---|"]
        for r in results:
            status = r.status.value.upper()
            if r.status in (CheckStatus.FAIL, CheckStatus.ERROR):
                status = f"**{status}**"
            margin = f"{r.margin:.3%}" if r.margin is not None else ""
            lines.append(
                f"| `{r.check_id}` | {status} | {_cell(r.message)} | {_cell(r.limit or '')} "
                f"| {margin} |"
            )
        lines.append("")
    return lines


def _provenance_section(design: Design) -> list[str]:
    lines = ["## Provenance", ""]
    for v in design.graph.values():
        p = v.provenance
        lines.append(f"- `{v.id}` = {_fmt(v)}: {p.source.describe()}")
        if p.inputs:
            lines.append("  - inputs: " + ", ".join(f"{k} <- `{i}`" for k, i in p.inputs.items()))
        if p.options:
            lines.append("  - options: " + ", ".join(f"{k}={o!r}" for k, o in p.options.items()))
        for name, rng in p.valid_ranges.items():
            lines.append(f"  - valid range of {name}: {rng.describe()}")
    return [*lines, ""]


def _environment_section(manifest: dict[str, Any]) -> list[str]:
    lines = ["## Environment", ""]
    for key in ("madphy_version", "python_version", "platform", "git_commit", "git_dirty"):
        lines.append(f"- {key}: `{manifest.get(key)}`")
    deps = manifest.get("dependencies", {})
    lines.append("- dependencies: " + ", ".join(f"{k} {v}" for k, v in deps.items()))
    return [*lines, ""]


def render_report(design: Design, report: VerificationReport, manifest: dict[str, Any]) -> str:
    """Render the Markdown report and check it for unsupported claim wording."""
    verdict = "PASSED" if report.passed else "FAILED"
    lines = [
        f"# MadPhy design report: {design.spec.name}",
        "",
        SAFETY_NOTICE,
        "",
        f"- **Domain plugin:** `{design.plugin}`",
        f"- **Tier claimed:** {design.tier_claim.value}. {TIER_GATES[design.tier_claim]}",
        f"- **Design checks:** {verdict}",
        f"- **Spec hash:** `{manifest.get('spec_hash', '')}`",
        f"- **Created (UTC):** {manifest.get('created_utc', '')}",
        "",
    ]
    if design.spec.description:
        lines += [f"_{design.spec.description}_", ""]
    lines += _flags_section(design, report)
    lines += _spec_section(design)
    lines += _card_section(design)
    lines += _not_computed_section(design)
    lines += _assumptions_section(design)
    lines += _verification_section(report)
    lines += _provenance_section(design)
    lines += _environment_section(manifest)
    text = "\n".join(lines)
    check_claim_wording(text)
    return text
