"""Desktop app back end: AppApi (JSON in, JSON out) and the token-guarded local server."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from madphy.app.api import AppApi
from madphy.app.server import start_server
from madphy.llm.assistant import AI_LABEL
from tests.fixtures.fake_ai import FakeClient

ROOT = Path(__file__).resolve().parents[3]
SPEC = ROOT / "examples" / "methalox_5kN_bell" / "spec.json"


def _wait(api: AppApi, job: dict[str, Any]) -> dict[str, Any]:
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        state = api.poll(job["id"], 0)
        if state["done"]:
            return state
        time.sleep(0.05)
    raise AssertionError("job did not finish")


@pytest.fixture(scope="module")
def designed(tmp_path_factory: pytest.TempPathFactory) -> AppApi:
    api = AppApi(tmp_path_factory.mktemp("runs"))
    api.open_spec(str(SPEC))
    state = _wait(api, api.design())
    assert state["error"] is None, state["error"]
    return api


def test_examples_and_open_spec(tmp_path: Path) -> None:
    api = AppApi(tmp_path)
    assert any(
        e["path"].endswith("methalox_5kN_bell\\spec.json")
        or e["path"].endswith("methalox_5kN_bell/spec.json")
        for e in api.examples()
    )
    opened = api.open_spec(str(SPEC))
    assert opened["domain"] == "rocket_engine"
    assert opened["name"] == "methalox-5kN-bell"
    assert json.loads(opened["text"])["name"] == "methalox-5kN-bell"
    assert api.state()["designed"] is False


def test_design_job_reports_checks_and_headline(designed: AppApi) -> None:
    s = designed.summary()
    assert s["passed"] in (True, False)
    assert len(s["checks"]) > 10
    first = s["checks"][0]
    assert {"check_id", "status", "severity", "message", "description"} <= first.keys()
    keys = [h["key"] for h in s["headline"]]
    assert "thrust" in keys and "specific_impulse" in keys
    assert all(h["text"] for h in s["headline"])


def test_calculations_cover_every_node_with_numbers_and_formulas(designed: AppApi) -> None:
    calc = designed.calculations()
    nodes = calc["nodes"]
    assert designed.result is not None
    assert len(nodes) == len(designed.result.design.graph.values())
    ids = {n["id"] for n in nodes}
    for n in nodes:
        assert all(i["id"] in ids for i in n["inputs"])
    isp = next(n for n in nodes if n["label"] == "specific_impulse")
    assert "C_F" in isp["formula"] and "c*" in isp["formula"]
    assert {i["name"] for i in isp["inputs"]} == {"thrust_coefficient", "characteristic_velocity"}
    assert isp["citations"] and isp["kind"] == "equation"
    assert isp["value"]["text"].endswith("m/s")
    arrays = [n for n in nodes if n["value"]["n"] > 1]
    assert arrays and all(len(n["value"]["values"]) <= 200 for n in arrays)


def test_preview_gives_parts_cuts_and_overlays(designed: AppApi) -> None:
    p = designed.preview()
    assert p["parts"] and all(len(x["x"]) == len(x["r_out"]) for x in p["parts"])
    assert any(c["kind"] == "channels" for c in p["cuts"])
    assert "hot_wall_temperature_profile" in p["overlays"]
    o = p["overlays"]["hot_wall_temperature_profile"]
    assert len(o["x"]) == len(o["values"]) and o["unit"]
    assert "not the built mesh" in p["label"]


def test_save_spec_version_validates_and_never_overwrites(tmp_path: Path) -> None:
    api = AppApi(tmp_path)
    api.open_spec(str(SPEC))
    original = SPEC.read_text(encoding="utf-8")
    bad = api.validate_spec("{not json")
    assert bad["ok"] is False and bad["errors"]
    data = json.loads(original)
    data["chamber_pressure"] = "not a pressure"
    assert api.validate_spec(json.dumps(data))["ok"] is False
    with pytest.raises(Exception, match="chamber_pressure"):
        api.save_spec_version(json.dumps(data))
    assert not list((tmp_path / "edited_specs").glob("*.json"))
    data = json.loads(original)
    data["nozzle"]["throat_curvature_ratio"] = 1.5
    opened = api.save_spec_version(json.dumps(data))
    assert opened["path"].endswith("methalox-5kN-bell-v1.json")
    assert opened["name"] == "methalox-5kN-bell-v1"
    assert SPEC.read_text(encoding="utf-8") == original
    assert api.save_spec_version(json.dumps(data))["name"] == "methalox-5kN-bell-v2"


def test_ai_answer_is_labelled_and_not_saved(designed: AppApi) -> None:
    designed.client_factory = lambda: FakeClient(json.dumps({"numbers": [], "notes": "n"}))
    state = _wait(designed, designed.ai_answer())
    assert state["error"] is None
    assert state["result"]["label"] == AI_LABEL
    assert state["result"]["text"].startswith(AI_LABEL)


def test_ai_suggestion_waits_for_apply_or_skip(designed: AppApi) -> None:
    change = {"path": "nozzle.throat_curvature_ratio", "new_value_json": "1.5"}
    designed.client_factory = lambda: FakeClient(json.dumps({"changes": [change], "reason": "why"}))
    before = designed.state()["spec_path"]
    state = _wait(designed, designed.ai_suggest())
    rows = state["result"]["changes"]
    assert rows[0]["path"] == "nozzle.throat_curvature_ratio" and rows[0]["new"] == "1.5"
    assert designed.state()["spec_path"] == before  # nothing applied yet
    designed.ai_skip()
    assert designed.state()["suggestion"] is False


def test_only_one_job_at_a_time(designed: AppApi) -> None:
    gate = threading.Event()

    def slow() -> FakeClient:
        gate.wait(30)
        return FakeClient(json.dumps({"numbers": [], "notes": "n"}))

    designed.client_factory = slow
    job = designed.ai_answer()
    with pytest.raises(Exception, match="busy"):
        designed.ai_answer()
    gate.set()
    _wait(designed, job)


# --- server -------------------------------------------------------------------------------


def _post(url: str, token: str | None, args: list[Any]) -> tuple[int, Any]:
    req = urllib.request.Request(url, data=json.dumps({"args": args}).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    if token is not None:
        req.add_header("X-MadPhy-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def test_server_needs_the_token_and_dispatches(tmp_path: Path) -> None:
    server, url, token = start_server(AppApi(tmp_path))
    try:
        base = url.split("?")[0]
        assert _post(base + "api/examples", None, [])[0] == 403
        assert _post(base + "api/examples", "wrong", [])[0] == 403
        status, body = _post(base + "api/examples", token, [])
        assert status == 200 and body["ok"] and body["result"]
        assert _post(base + "api/__init__", token, [])[0] == 404
        status, body = _post(base + "api/open_spec", token, [str(tmp_path / "missing.json")])
        assert status == 200 and body["ok"] is False and body["error"]
        with urllib.request.urlopen(base, timeout=30) as r:
            assert b"MadPhy" in r.read()
        with urllib.request.urlopen(base + "app.js", timeout=30) as r:
            assert r.headers["Content-Type"].startswith("text/javascript")
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "../api.py", timeout=30)
    finally:
        server.shutdown()


def test_problem_statement_rounds_and_accept(tmp_path: Path) -> None:
    from tests.unit.core.test_solve import STATEMENT, _draft, _fix, _spec

    api = AppApi(tmp_path)
    api.client_factory = lambda: FakeClient(
        [_draft(_spec("1 cm")), _fix("nozzle.chamber.characteristic_length", "1 m")]
    )
    state = _wait(api, api.problem_solve(STATEMENT, 3))
    assert state["error"] is None, state["error"]
    rounds = state["result"]["rounds"]
    assert [r["passed"] for r in rounds] == [False, True]
    assert "spec" not in rounds[0]
    assert state["result"]["choices"][1]["path"] == "mixture_ratio"
    assert any(line.startswith("round 2") for line in state["log"])
    assert not (tmp_path / "ai_specs").exists()  # nothing saved before Accept
    opened = api.problem_accept(2)
    assert opened["name"] == "student-kerolox-ai1"
    assert "chosen by AI: mixture_ratio" in opened["resolved"]["description"]
    assert api.state()["spec_path"] == opened["path"]
