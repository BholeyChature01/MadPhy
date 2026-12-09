"""Problem statement -> AI draft -> solver loop (ADR-0006 step 1); fake AI, real solver."""

from __future__ import annotations

import copy
import json
import threading
from pathlib import Path
from typing import Any

import pytest

from madphy.core.errors import MadPhyError, SpecError
from madphy.core.spec import load_spec
from madphy.llm.assistant import Suggestion, apply_suggestion
from madphy.llm.solve import accept, solve_problem
from tests.fixtures.fake_ai import FakeClient

ROOT = Path(__file__).resolve().parents[3]
STATEMENT = "A 5 kN sea-level LOX/kerosene engine for a student sounding rocket."


def _spec(l_star: str = "1 m") -> dict[str, Any]:
    """The kerolox example without cooling, injector, feed or assembly (designs in ms)."""
    d = json.loads((ROOT / "examples" / "kerolox_5kN_bell" / "spec.json").read_text("utf-8"))
    for k in ("injector", "feed", "assembly"):
        d.pop(k)
    d["nozzle"].pop("cooling")
    d["nozzle"]["chamber"]["characteristic_length"] = l_star
    d["name"] = "student-kerolox"
    return d


CHOICES = [
    {"path": "thrust", "value_json": '"5 kN"', "from_statement": True, "reason": "stated"},
    {
        "path": "mixture_ratio",
        "value_json": "2.3",
        "from_statement": False,
        "reason": "near Isp peak",
    },
]


def _draft(spec: dict[str, Any] | str, *, supported: bool = True, why: str = "") -> str:
    return json.dumps(
        {
            "supported": supported,
            "unsupported_reason": why,
            "spec_json": spec if isinstance(spec, str) else json.dumps(spec),
            "choices": CHOICES,
            "open_questions": ["What burn time?"],
        }
    )


def _fix(path: str, value: Any, reason: str = "lengthen the chamber") -> str:
    return json.dumps(
        {"changes": [{"path": path, "new_value_json": json.dumps(value)}], "reason": reason}
    )


def test_unsupported_engine_stops_with_the_reason(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.chdir(tmp_path)
    fake = FakeClient(_draft("{}", supported=False, why="turbofans are not in MadPhy yet"))
    with pytest.raises(MadPhyError, match="turbofans are not in MadPhy yet"):
        solve_problem("a 20 kN turbofan", client=fake)
    assert not list(tmp_path.rglob("*"))


def test_draft_request_carries_statement_schema_and_example() -> None:
    fake = FakeClient(_draft(_spec()))
    solve_problem(STATEMENT, client=fake)
    sent = fake.requests[0]
    assert STATEMENT in sent["messages"][0]["content"]
    assert '"characteristic_length"' in sent["messages"][0]["content"]  # schema and example
    assert sent["output_config"]["format"]["type"] == "json_schema"


def test_invalid_draft_is_repaired_then_designed() -> None:
    bad = _spec()
    bad.pop("thrust")
    fake = FakeClient([_draft(bad), _draft(_spec())])
    sol = solve_problem(STATEMENT, client=fake)
    assert "thrust" in fake.requests[1]["messages"][0]["content"]  # errors sent back
    assert [c.passed for c in sol.candidates] == [True]
    assert sol.open_questions == ["What burn time?"]
    assert sol.choices[1].path == "mixture_ratio" and not sol.choices[1].from_statement


def test_two_failed_repairs_stop_with_the_errors() -> None:
    fake = FakeClient([_draft("not json"), _draft("{}"), _draft('{"domain": "x"}')])
    with pytest.raises(MadPhyError, match="after 2 repairs"):
        solve_problem(STATEMENT, client=fake)
    assert len(fake.requests) == 3


def test_failing_check_is_fixed_in_round_2() -> None:
    fake = FakeClient([_draft(_spec("1 cm")), _fix("nozzle.chamber.characteristic_length", "1 m")])
    sol = solve_problem(STATEMENT, client=fake)
    first, second = sol.candidates
    assert (first.passed, second.passed) == (False, True)
    assert "rocket_engine.chamber_cylinder_positive" in [f["check_id"] for f in first.failed]
    assert second.round == 2 and second.reason == "lengthen the chamber"
    assert second.changes == [{"path": "nozzle.chamber.characteristic_length", "new": '"1 m"'}]
    assert any(h["key"] == "thrust" for h in second.headline)  # solver values
    assert len(fake.requests) == 2  # no AI call after the passing round


def test_loop_stops_at_max_rounds() -> None:
    fake = FakeClient([_draft(_spec("1 cm")), _fix("nozzle.chamber.characteristic_length", "2 cm")])
    sol = solve_problem(STATEMENT, client=fake, max_rounds=2)
    assert [c.passed for c in sol.candidates] == [False, False]
    assert len(fake.requests) == 2


@pytest.mark.parametrize("rounds", [0, 9])
def test_max_rounds_is_limited(rounds: int) -> None:
    with pytest.raises(MadPhyError, match="1 to 8"):
        solve_problem(STATEMENT, client=FakeClient("{}"), max_rounds=rounds)


def test_stop_ends_the_loop_after_the_current_round() -> None:
    cancel = threading.Event()
    fake = FakeClient([_draft(_spec("1 cm")), _fix("nozzle.chamber.characteristic_length", "1 m")])

    def log(msg: str) -> None:
        if msg.startswith("round 1"):
            cancel.set()

    sol = solve_problem(STATEMENT, client=fake, log=log, cancel=cancel)
    assert len(sol.candidates) == 1 and len(fake.requests) == 1


def test_invalid_ai_fix_ends_the_loop_and_keeps_earlier_rounds() -> None:
    fake = FakeClient([_draft(_spec("1 cm")), _fix("nozzle.chamber.characteristic_length", "big")])
    messages: list[str] = []
    sol = solve_problem(STATEMENT, client=fake, log=messages.append)
    assert len(sol.candidates) == 1
    assert any("rejected" in m for m in messages)


def test_nothing_is_written_before_accept(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.chdir(tmp_path)
    fake = FakeClient([_draft(_spec("1 cm")), _fix("nozzle.chamber.characteristic_length", "1 m")])
    solve_problem(STATEMENT, client=fake)
    assert not list(tmp_path.rglob("*"))


def test_accept_writes_a_validated_spec_listing_every_ai_input(tmp_path: Path) -> None:
    fake = FakeClient([_draft(_spec("1 cm")), _fix("nozzle.chamber.characteristic_length", "1 m")])
    sol = solve_problem(STATEMENT, client=fake)
    out = accept(sol, 2, tmp_path)
    assert out == tmp_path / "ai_specs" / "student-kerolox-ai1.json"
    spec = load_spec(out)
    assert STATEMENT in spec.description
    assert "chosen by AI: mixture_ratio = 2.3 (near Isp peak)" in spec.description
    assert "from the statement: thrust" in spec.description
    assert "changed by AI in round 2: nozzle.chamber.characteristic_length" in spec.description
    with pytest.raises(MadPhyError, match="no round 3"):
        accept(sol, 3, tmp_path)


def test_ai_name_cannot_write_outside_ai_specs(tmp_path: Path) -> None:
    spec_file = tmp_path / "in" / "spec.json"
    spec_file.parent.mkdir()
    spec_file.write_text(json.dumps(_spec()), encoding="utf-8")
    s = Suggestion.model_validate_json(_fix("name", "../../evil"))
    with pytest.raises(SpecError, match="name"):
        apply_suggestion(spec_file, s, tmp_path / "runs")
    assert not (tmp_path / "runs").exists() and not list(tmp_path.rglob("evil*"))


def test_draft_copy_is_not_shared_between_rounds() -> None:
    fake = FakeClient([_draft(_spec("1 cm")), _fix("nozzle.chamber.characteristic_length", "1 m")])
    sol = solve_problem(STATEMENT, client=fake)
    first, second = sol.candidates
    assert first.spec["nozzle"]["chamber"]["characteristic_length"] == "1 cm"
    assert second.spec["nozzle"]["chamber"]["characteristic_length"] == "1 m"
    assert copy.deepcopy(first.spec) == first.spec
