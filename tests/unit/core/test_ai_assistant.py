"""AI assistant (ADR-0005): proposals only on Apply, AI numbers only in the labelled window."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from madphy.core.errors import MadPhyError, SpecError
from madphy.core.run import run_design
from madphy.core.spec import load_spec
from madphy.llm.assistant import (
    AI_LABEL,
    DEFAULT_MODEL,
    AiUnavailableError,
    Suggestion,
    ai_answer,
    apply_suggestion,
    explain_cfd,
    make_client,
    suggest_change,
)

ROOT = Path(__file__).resolve().parents[3]
SPEC = ROOT / "examples" / "methalox_5kN_bell" / "spec.json"


class FakeClient:
    """Records requests; answers with a fixed text (or a refusal)."""

    def __init__(self, text: str, stop: str = "end_turn") -> None:
        self.requests: list[dict[str, Any]] = []
        block = SimpleNamespace(type="text", text=text)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self._reply = SimpleNamespace(stop_reason=stop, content=[block], stop_details=None)

    def _create(self, **kw: Any) -> Any:
        self.requests.append(kw)
        return self._reply


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return run_design(SPEC, tmp_path_factory.mktemp("runs"))


def _suggestion(path: str, value: Any) -> str:
    return json.dumps(
        {"changes": [{"path": path, "new_value_json": json.dumps(value)}], "reason": "test"}
    )


def test_suggest_change_asks_for_structured_json_with_the_default_model(run: Any) -> None:
    fake = FakeClient(_suggestion("nozzle.throat_curvature_ratio", 2.0))
    s = suggest_change(run.design, run.verification, client=fake)
    assert s.changes[0].path == "nozzle.throat_curvature_ratio" and s.reason == "test"
    req = fake.requests[0]
    assert req["model"] == DEFAULT_MODEL
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert "throat_curvature_ratio" in req["messages"][0]["content"]  # the spec is sent


def test_model_can_be_set_from_the_environment(run: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MADPHY_AI_MODEL", "claude-sonnet-5-5")
    fake = FakeClient(_suggestion("nozzle.throat_curvature_ratio", 2.0))
    suggest_change(run.design, run.verification, client=fake)
    assert fake.requests[0]["model"] == "claude-sonnet-5-5"


def test_apply_writes_a_new_validated_spec_version(tmp_path: Path) -> None:
    s = Suggestion.model_validate_json(_suggestion("nozzle.throat_curvature_ratio", 2.0))
    first = apply_suggestion(SPEC, s, tmp_path)
    assert first == tmp_path / "ai_specs" / "methalox-5kN-bell-ai1.json"
    spec = load_spec(first)
    assert spec.nozzle.throat_curvature_ratio == 2.0  # type: ignore[attr-defined]
    assert spec.name == "methalox-5kN-bell-ai1"
    assert apply_suggestion(first, s, tmp_path).name == "methalox-5kN-bell-ai2.json"
    assert json.loads(SPEC.read_text())["nozzle"]["throat_curvature_ratio"] == 1.5  # untouched


@pytest.mark.parametrize(
    ("path", "value", "error", "match"),
    [
        ("domain", "toy", MadPhyError, "may not change"),
        ("nozzle.no_such_section.x", 1, MadPhyError, "no_such_section"),
        ("nozzle.throat_curvature_ratio", "big", SpecError, "throat_curvature_ratio"),
    ],
)
def test_bad_suggestions_are_refused_and_leave_no_file(
    tmp_path: Path, path: str, value: Any, error: type[Exception], match: str
) -> None:
    s = Suggestion.model_validate_json(_suggestion(path, value))
    with pytest.raises(error, match=match):
        apply_suggestion(SPEC, s, tmp_path)
    assert not list(tmp_path.rglob("*.json"))


def test_ai_answer_is_labelled_and_compared_with_the_solver(run: Any) -> None:
    solver = run.design.card["mass_flow"].quantity.m_as("kg/s")
    answer = {
        "numbers": [
            {"quantity": "mass_flow", "value": solver * 1.01, "unit": "kg/s", "steps": "p0 A*/c*"},
            {"quantity": "made_up", "value": 1.0, "unit": "m", "steps": "?"},
        ],
        "notes": "hand calculation",
    }
    fake = FakeClient(json.dumps(answer))
    text = ai_answer(run.design, client=fake)
    assert text.startswith(AI_LABEL)
    assert "+1.0" in text and "p0 A*/c*" in text
    assert "no solver value" in text
    sent = fake.requests[0]["messages"][0]["content"]
    assert f"{solver:.4g}" not in sent  # the AI is not shown the solver's answer


def test_explain_cfd_is_labelled(run: Any) -> None:
    text = explain_cfd(run.design, "| mass_flow | 1.8 | 1.9 |", client=FakeClient("It is close."))
    assert text.startswith(AI_LABEL) and "It is close." in text


def test_refusal_is_reported(run: Any) -> None:
    with pytest.raises(MadPhyError, match="declined"):
        ai_answer(run.design, client=FakeClient("", stop="refusal"))


def test_ai_never_writes_into_the_run(run: Any) -> None:
    before = {p: p.read_bytes() for p in run.run_dir.rglob("*") if p.is_file()}
    ai_answer(run.design, client=FakeClient(json.dumps({"numbers": [], "notes": ""})))
    explain_cfd(run.design, "x", client=FakeClient("ok"))
    after = {p: p.read_bytes() for p in run.run_dir.rglob("*") if p.is_file()}
    assert before == after


def test_missing_sdk_says_how_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "anthropic", None)
    with pytest.raises(AiUnavailableError, match=r"madphy\[ai\]"):
        make_client()
