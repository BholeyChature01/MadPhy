"""AI assistant for design rounds (ADR-0005): proposals, an alternative answer, CFD help.

What the AI may do, and where its output goes:

* ``suggest_change``: propose spec edits (field paths, new values, reason). Nothing changes until
  the user presses Apply; ``apply_suggestion`` then writes a new spec version under
  ``<runs_dir>/ai_specs/`` and refuses it unless the plugin's spec schema accepts it. The solver
  designs that spec like any other.
* ``ai_answer``: the AI's own hand calculation of the design's numbers, from the spec inputs
  and the plugin's ``ai_givens`` only (it is not shown the solver's answers); MadPhy then lists
  the solver's value and the difference next to each AI number.
* ``explain_cfd``: the AI reads a CFD comparison and says what it sees.

Every text returned starts with ``AI_LABEL`` and is meant for the separate AI window only: none of
these functions writes to a run, design card, check or report, and no AI number is used as an
input. The SDK is the optional extra ``madphy[ai]``; credentials come from ``ant auth login`` or
``ANTHROPIC_API_KEY``; the model from ``MADPHY_AI_MODEL`` (default ``DEFAULT_MODEL``).
"""

from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Any

from pint.errors import DimensionalityError, UndefinedUnitError
from pydantic import BaseModel, ValidationError

from madphy.core.design import Design
from madphy.core.errors import MadPhyError, SpecError
from madphy.core.plugin import get_plugin, spec_models
from madphy.core.provenance import SourceKind, Value
from madphy.core.spec import SpecBase, format_validation_error
from madphy.core.verification import VerificationReport

__all__ = [
    "AI_LABEL",
    "DEFAULT_MODEL",
    "AiUnavailableError",
    "SpecChange",
    "Suggestion",
    "ai_answer",
    "apply_changes",
    "apply_suggestion",
    "explain_cfd",
    "make_client",
    "suggest_change",
    "validate_data",
    "write_ai_spec",
]

AI_LABEL = "AI's answer (not from the solver, not verified)"
DEFAULT_MODEL = "claude-opus-5-5"
MODEL_ENV = "MADPHY_AI_MODEL"
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_FIXED = frozenset({"domain", "schema_version"})


class AiUnavailableError(MadPhyError):
    """The AI cannot be reached: SDK not installed, not signed in, network or API error."""


class SpecChange(BaseModel):
    path: str
    new_value_json: str


class Suggestion(BaseModel):
    changes: list[SpecChange]
    reason: str


class AiNumber(BaseModel):
    quantity: str
    value: float
    unit: str
    steps: str


class AiAnswer(BaseModel):
    numbers: list[AiNumber]
    notes: str


def _schema(props: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


_SUGGESTION_SCHEMA = _schema(
    {
        "changes": {
            "type": "array",
            "items": _schema({"path": {"type": "string"}, "new_value_json": {"type": "string"}}),
        },
        "reason": {"type": "string"},
    }
)
_ANSWER_SCHEMA = _schema(
    {
        "numbers": {
            "type": "array",
            "items": _schema(
                {
                    "quantity": {"type": "string"},
                    "value": {"type": "number"},
                    "unit": {"type": "string"},
                    "steps": {"type": "string"},
                }
            ),
        },
        "notes": {"type": "string"},
    }
)


def make_client() -> Any:
    """An Anthropic client (credentials from ``ant auth login`` or ``ANTHROPIC_API_KEY``)."""
    try:
        import anthropic
    except ImportError:
        raise AiUnavailableError(
            "the AI needs the optional extra: uv sync --extra ai (pip install madphy[ai])"
        ) from None
    return anthropic.Anthropic()


def _why(exc: Exception) -> str:
    name = type(exc).__name__
    if name in {"AuthenticationError", "PermissionDeniedError"} or "auth" in str(exc).lower():
        return "not signed in to the Claude API: run 'ant auth login' or set ANTHROPIC_API_KEY"
    if name == "RateLimitError":
        return "the Claude API is rate limiting; try again later"
    if name in {"APIConnectionError", "APITimeoutError"}:
        return "cannot reach the Claude API (network)"
    return f"Claude API error: {exc}"


def _ask(client: Any, system: str, user: str, schema: dict[str, Any] | None) -> str:
    config: dict[str, Any] = {"effort": "medium"}
    if schema is not None:
        config["format"] = {"type": "json_schema", "schema": schema}
    try:
        resp = client.beta.messages.create(
            model=os.environ.get(MODEL_ENV) or DEFAULT_MODEL,
            max_tokens=16000,
            betas=[_FALLBACK_BETA],
            fallbacks="default",
            output_config=config,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
    except Exception as exc:
        if type(exc).__module__.split(".")[0] == "anthropic":
            raise AiUnavailableError(_why(exc)) from exc
        raise
    if resp.stop_reason == "refusal":
        raise MadPhyError("the AI declined this request")
    if resp.stop_reason == "max_tokens":
        raise MadPhyError("the AI answer was cut off (max_tokens)")
    return "".join(b.text for b in resp.content if b.type == "text")


def _scalars(design: Design, keys: list[str]) -> str:
    out = []
    for k in keys:
        v = design.card[k]
        assert isinstance(v, Value)
        out.append(f"{k} = {v.quantity:~.6g}")
    return "\n".join(out)


def _scalar_keys(design: Design) -> list[str]:
    return [
        k
        for k, v in design.card.items()
        if isinstance(v, Value) and not getattr(v.quantity.magnitude, "ndim", 0)
    ]


def _spec_json(design: Design) -> str:
    return json.dumps(design.spec.model_dump(mode="json"), indent=1)


def suggest_change(
    design: Design,
    report: VerificationReport,
    *,
    cfd_comparison: str | None = None,
    client: Any = None,
) -> Suggestion:
    """Ask the AI for spec edits; returns the proposal only (Apply is the user's)."""
    checks = "\n".join(f"{r.status.value} {r.check_id}: {r.message}" for r in report.results)
    user = (
        f"Spec (JSON):\n{_spec_json(design)}\n\nCheck results:\n{checks}\n\n"
        f"Computed values:\n{_scalars(design, _scalar_keys(design))}\n"
        + (f"\nLast CFD comparison:\n{cfd_comparison}\n" if cfd_comparison else "")
    )
    system = (
        "You help an engineer iterate a design in MadPhy, a physics design tool. Propose one to "
        "three edits to the spec that address failed checks or warnings, or improve the design "
        "against the CFD comparison if given. Each change has 'path' (dot path of an existing "
        "spec field, e.g. 'nozzle.throat_curvature_ratio') and 'new_value_json' (the new value "
        "as JSON, quantities as strings with units like \"3 mm\"). Do not change 'domain' or "
        "'schema_version'. 'reason' explains why, in two or three sentences. The engineer "
        "decides whether to apply it; the solver then recomputes everything."
    )
    text = _ask(client or make_client(), system, user, _SUGGESTION_SCHEMA)
    try:
        return Suggestion.model_validate_json(text)
    except ValidationError as exc:
        raise MadPhyError(f"the AI's suggestion is not in the expected form: {exc}") from exc


def apply_changes(data: dict[str, Any], changes: list[SpecChange]) -> dict[str, Any]:
    """A copy of spec ``data`` with the AI's changes applied (not yet validated)."""
    data = copy.deepcopy(data)
    for change in changes:
        parts = change.path.split(".")
        if parts[0] in _FIXED:
            raise MadPhyError(f"the AI may not change {change.path!r}")
        node = data
        for i, p in enumerate(parts[:-1]):
            if not isinstance(node.get(p), dict):
                raise MadPhyError(f"spec has no section {'.'.join(parts[: i + 1])!r}")
            node = node[p]
        try:
            node[parts[-1]] = json.loads(change.new_value_json)
        except json.JSONDecodeError as exc:
            raise MadPhyError(f"{change.path}: value is not JSON ({exc})") from exc
    return data


def validate_data(data: dict[str, Any]) -> SpecBase:
    """Validate spec ``data`` with its domain's spec model (SpecError naming the fields)."""
    models = spec_models()
    model = models.get(str(data.get("domain")))
    if model is None:
        raise SpecError(f"unknown domain {data.get('domain')!r} (known: {sorted(models)})")
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise SpecError(f"invalid spec\n{format_validation_error(exc)}") from exc


def write_ai_spec(data: dict[str, Any], runs_dir: Path) -> Path:
    """Validate, then write ``data`` as ``<runs_dir>/ai_specs/<name>-ai<N>.json``."""
    validate_data(data)  # first: the name is checked before it becomes a file name
    base = re.sub(r"-ai\d+$", "", str(data["name"]))
    out_dir = Path(runs_dir) / "ai_specs"
    out_dir.mkdir(parents=True, exist_ok=True)
    taken = [
        int(m.group(1))
        for p in out_dir.glob(f"{base}-ai*.json")
        if (m := re.fullmatch(rf"{re.escape(base)}-ai(\d+)\.json", p.name))
    ]
    data = {**data, "name": f"{base}-ai{max(taken, default=0) + 1}"}
    validate_data(data)  # the suffix can push the name past its length limit
    out = out_dir / f"{data['name']}.json"
    out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return out


def apply_suggestion(spec_path: Path, suggestion: Suggestion, runs_dir: Path) -> Path:
    """Write the edited spec as ``<runs_dir>/ai_specs/<name>-ai<N>.json`` if it validates."""
    data = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    return write_ai_spec(apply_changes(data, suggestion.changes), runs_dir)


def ai_answer(design: Design, *, client: Any = None) -> str:
    """The AI's own hand calculation, with the solver's value and the difference beside it."""
    keys = _scalar_keys(design)
    givens = set(getattr(get_plugin(design.plugin), "ai_givens", ()))
    is_input = {
        k
        for k in keys
        if design.card[k].provenance.source.kind  # type: ignore[union-attr]
        in (SourceKind.SPEC_INPUT, SourceKind.DEFAULT)
    }
    given_keys = [k for k in keys if k in givens or k in is_input]
    asked = [k for k in keys if k not in given_keys]
    units = "\n".join(
        f"{k} [{design.card[k].quantity.units:~}]"  # type: ignore[union-attr]
        for k in asked
    )
    user = (
        f"Spec (JSON):\n{_spec_json(design)}\n\nGiven values:\n{_scalars(design, given_keys)}\n\n"
        f"Quantities you may compute (name [unit]):\n{units}\n"
    )
    system = (
        "Work out by hand, from the spec and the given values only, the most important "
        "quantities in the list (at most ten). For each give 'quantity' (a name from the list), "
        "'value', 'unit' and 'steps' (the formula, the numbers substituted and the result, one "
        "or two lines). Numbers and calculations only: no geometry, no design advice. Put any "
        "caveat in 'notes'."
    )
    text = _ask(client or make_client(), system, user, _ANSWER_SCHEMA)
    try:
        answer = AiAnswer.model_validate_json(text)
    except ValidationError as exc:
        raise MadPhyError(f"the AI's answer is not in the expected form: {exc}") from exc
    lines = [AI_LABEL, "", "quantity | AI | solver | difference | AI steps", "---"]
    for n in answer.numbers:
        entry = design.card.get(n.quantity)
        if not isinstance(entry, Value) or n.quantity not in asked:
            lines.append(f"{n.quantity} | {n.value:.5g} {n.unit} | no solver value | | {n.steps}")
            continue
        try:
            s = float(entry.quantity.m_as(n.unit or ""))
        except (DimensionalityError, UndefinedUnitError, ValueError):
            lines.append(f"{n.quantity} | {n.value:.5g} {n.unit} | unit mismatch | | {n.steps}")
            continue
        diff = f"{100 * (n.value / s - 1):+.1f} %" if s else "n/a"
        lines.append(
            f"{n.quantity} | {n.value:.5g} {n.unit} | {s:.5g} {n.unit} | {diff} | {n.steps}"
        )
    if answer.notes:
        lines += ["", f"AI notes: {answer.notes}"]
    return "\n".join(lines)


def explain_cfd(design: Design, comparison: str, *, client: Any = None) -> str:
    """The AI's reading of a CFD comparison (convergence, which differences matter, next step)."""
    user = (
        f"Spec (JSON):\n{_spec_json(design)}\n\nCFD vs prediction:\n{comparison}\n\n"
        "The CFD is axisymmetric Euler with a perfect gas; the prediction uses the same gas."
    )
    system = (
        "Explain this CFD comparison to an engineer in a short paragraph or a few bullets: what "
        "the differences mean, whether a finer mesh or more iterations is needed before trusting "
        "them, and what to try next. Do not invent results that are not in the comparison."
    )
    return f"{AI_LABEL}\n\n{_ask(client or make_client(), system, user, None)}"
