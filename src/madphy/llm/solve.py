"""Problem statement -> AI-drafted spec -> solver, with AI fixes (ADR-0006, step 1).

The AI chooses *inputs* only (ADR-0005): it drafts a spec from the engineer's statement, and
when checks fail it proposes spec edits (:func:`madphy.llm.assistant.suggest_change`). Every
result, check and headline number comes from the solver (:func:`madphy.core.run.execute`).
Rounds live in memory; nothing is written until :func:`accept`, which saves the chosen round's
spec under ``<runs_dir>/ai_specs/`` with every AI-chosen input listed in its description.
"""

from __future__ import annotations

import json
import threading
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel, ValidationError
from pydantic.json_schema import PydanticJsonSchemaWarning

from madphy.core.errors import MadPhyError, SpecError
from madphy.core.plugin import get_plugin, spec_models
from madphy.core.provenance import NotComputed, Value
from madphy.core.run import execute
from madphy.llm.assistant import (
    _ask,
    _schema,
    apply_changes,
    make_client,
    suggest_change,
    validate_data,
    write_ai_spec,
)

__all__ = ["MAX_ROUNDS", "Candidate", "Choice", "Solution", "accept", "solve_problem"]

ROOT = Path(__file__).resolve().parents[3]
MAX_ROUNDS = 8
_REPAIRS = 2


class Choice(BaseModel):
    path: str
    value_json: str
    from_statement: bool
    reason: str


class _Draft(BaseModel):
    supported: bool
    unsupported_reason: str
    spec_json: str
    choices: list[Choice]
    open_questions: list[str]


_DRAFT_SCHEMA = _schema(
    {
        "supported": {"type": "boolean"},
        "unsupported_reason": {"type": "string"},
        "spec_json": {"type": "string"},
        "choices": {
            "type": "array",
            "items": _schema(
                {
                    "path": {"type": "string"},
                    "value_json": {"type": "string"},
                    "from_statement": {"type": "boolean"},
                    "reason": {"type": "string"},
                }
            ),
        },
        "open_questions": {"type": "array", "items": {"type": "string"}},
    }
)

_SYSTEM = (
    "You are the drafting step of MadPhy, a physics design tool for aerospace propulsion. From "
    "the engineer's problem statement, write one complete spec that follows the given JSON "
    "schema exactly. MadPhy's solver computes every result and runs every check: you choose "
    "inputs only. If the statement asks for an engine this schema cannot describe, set "
    "'supported' to false, say why in 'unsupported_reason' and set 'spec_json' to \"{}\". "
    "'spec_json' is the spec as a JSON string; quantities are strings with units, such as "
    "\"20 bar\". Give a short 'name' (letters, digits, '-', '_', '.'). Include the same sections "
    "as the example (cooling, injector, feed, assembly) unless the statement rules them out. "
    "List every input you set in 'choices': its dot path, its value as JSON, 'from_statement' "
    "true only when the statement gives it, and a one-sentence reason. For inputs the statement "
    "leaves out, prefer conservative, commonly published values and say so in the reason. In "
    "'open_questions' list up to five things the statement leaves out that change the design most."
)


@dataclass(frozen=True)
class Candidate:
    """One solver round: the spec it designed and what the solver found."""

    round: int
    spec: dict[str, Any]
    changes: list[dict[str, str]]  # AI edits that produced this spec (empty for the draft)
    reason: str
    passed: bool
    failed: list[dict[str, str]]
    counts: dict[str, int]
    headline: list[dict[str, str]]
    error: str | None = None


@dataclass
class Solution:
    statement: str
    choices: list[Choice]
    open_questions: list[str]
    candidates: list[Candidate] = field(default_factory=list)


def _example(domain: str) -> str:
    for p in sorted((ROOT / "examples").glob("*/spec.json")):
        text = p.read_text(encoding="utf-8")
        if json.loads(text).get("domain") == domain:
            return text
    return "(no example)"


def _check_draft(text: str, domain: str) -> tuple[dict[str, Any] | None, str]:
    """(spec data, "") if the draft validates, else (None, the errors in words)."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"spec_json is not JSON: {exc}"
    if not isinstance(data, dict):
        return None, "spec_json must be a JSON object"
    if data.get("domain") != domain:
        return None, f"'domain' must be {domain!r}"
    try:
        validate_data(data)
    except SpecError as exc:
        return None, str(exc)
    return data, ""


def _draft(
    statement: str, domain: str, client: Any, log: Callable[[str], None]
) -> tuple[_Draft, dict[str, Any]]:
    model = spec_models()[domain]
    with warnings.catch_warnings():  # unit-valued defaults are left out of the schema; harmless
        warnings.simplefilter("ignore", PydanticJsonSchemaWarning)
        schema = json.dumps(model.model_json_schema())
    context = (
        f"Domain: {domain}, schema_version {model.SCHEMA_VERSION!r}\n\n"
        f"JSON schema of the spec:\n{schema}\n\n"
        f"Example spec (inputs only, not a recommendation):\n{_example(domain)}\n\n"
        f"Problem statement:\n{statement}\n"
    )
    user, errors = context, ""
    for attempt in range(_REPAIRS + 1):
        try:
            draft = _Draft.model_validate_json(_ask(client, _SYSTEM, user, _DRAFT_SCHEMA))
        except ValidationError as exc:
            raise MadPhyError(f"the AI's draft is not in the expected form: {exc}") from exc
        if not draft.supported:
            raise MadPhyError(f"MadPhy cannot design this yet: {draft.unsupported_reason}")
        data, errors = _check_draft(draft.spec_json, domain)
        if data is not None:
            return draft, data
        if attempt < _REPAIRS:
            log(f"draft rejected, asking for repair {attempt + 1} of {_REPAIRS}: {errors}")
            user = (
                f"{context}\nYour previous spec_json:\n{draft.spec_json}\n\n"
                f"MadPhy rejected it:\n{errors}\n\nReturn the corrected draft."
            )
    raise MadPhyError(f"the AI's draft is still invalid after {_REPAIRS} repairs:\n{errors}")


def _headline(design: Any) -> list[dict[str, str]]:
    out = []
    for k in getattr(get_plugin(design.plugin), "headline", ()):
        e = design.card.get(k)
        if isinstance(e, Value) and np.size(e.quantity.magnitude) == 1:
            out.append({"key": k, "text": f"{e.quantity:~.5g}"})
        elif isinstance(e, NotComputed):
            out.append({"key": k, "text": f"not computed: {e.reason}"})
    return out


def solve_problem(
    statement: str,
    *,
    domain: str = "rocket_engine",
    max_rounds: int = 4,
    client: Any = None,
    log: Callable[[str], None] = lambda _: None,
    cancel: threading.Event | None = None,
) -> Solution:
    """Draft a spec from ``statement``, then design and fix it for up to ``max_rounds`` rounds.

    Stops when every check passes, at ``max_rounds``, on ``cancel``, when the AI proposes no
    change or an invalid one, or when the solver raises. Writes nothing.
    """
    if not statement.strip():
        raise MadPhyError("write a problem statement first")
    if not 1 <= max_rounds <= MAX_ROUNDS:
        raise MadPhyError(f"rounds must be 1 to {MAX_ROUNDS}")
    client = client or make_client()
    log("asking the AI to draft a spec from the problem statement (inputs only)")
    draft, data = _draft(statement, domain, client, log)
    sol = Solution(statement, draft.choices, draft.open_questions)
    changes: list[dict[str, str]] = []
    reason = "first draft"
    for n in range(1, max_rounds + 1):
        try:
            design, report = execute(validate_data(data))
        except MadPhyError as exc:
            sol.candidates.append(
                Candidate(n, data, changes, reason, False, [], {}, [], error=str(exc))
            )
            log(f"round {n}: the solver stopped: {exc}")
            break
        failed = [
            {"check_id": r.check_id, "status": r.status.value, "message": r.message}
            for r in report.failures()
        ]
        counts = {s: sum(r.status.value == s for r in report.results) for s in ("pass", "warn")}
        counts["fail"] = len(failed)
        sol.candidates.append(
            Candidate(n, data, changes, reason, report.passed, failed, counts, _headline(design))
        )
        log(f"round {n}: checks {'PASSED' if report.passed else f'FAILED ({len(failed)})'}")
        if report.passed or n == max_rounds:
            break
        if cancel is not None and cancel.is_set():
            log("stopped")
            break
        log("asking the AI to fix the failed checks (inputs only)")
        s = suggest_change(design, report, client=client)
        if not s.changes:
            log("the AI proposed no change")
            break
        try:
            new = apply_changes(data, s.changes)
            validate_data(new)
        except MadPhyError as exc:
            log(f"the AI's change was rejected: {exc}")
            break
        data, reason = new, s.reason
        changes = [{"path": c.path, "new": c.new_value_json} for c in s.changes]
    return sol


def accept(solution: Solution, round_no: int, runs_dir: Path) -> Path:
    """Save round ``round_no``'s spec under ``<runs_dir>/ai_specs/``, AI inputs listed."""
    rounds = {c.round: c for c in solution.candidates}
    if round_no not in rounds:
        raise MadPhyError(f"no round {round_no}")
    lines = [
        "Drafted by MadPhy's AI from this problem statement (AI chose inputs only; every result "
        f"comes from the solver): {solution.statement}"
    ]
    for c in solution.choices:
        lines.append(
            f"from the statement: {c.path} = {c.value_json}"
            if c.from_statement
            else f"chosen by AI: {c.path} = {c.value_json} ({c.reason})"
        )
    for cand in solution.candidates[1:round_no]:
        lines += [
            f"changed by AI in round {cand.round}: {ch['path']} = {ch['new']} ({cand.reason})"
            for ch in cand.changes
        ]
    data = dict(rounds[round_no].spec)
    if data.get("description"):
        lines.append(f"AI's description: {data['description']}")
    data["description"] = "\n".join(lines)
    return write_ai_spec(data, runs_dir)
